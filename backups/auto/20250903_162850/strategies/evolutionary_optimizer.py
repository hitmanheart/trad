import json
import random

from copy import deepcopy
from datetime import datetime
from typing import Callable, Dict, List, Optional

import numpy as np

from core.governance.version_control import get_git_commit_hash
from core.logging.log_config import get_logger

# 替换sklearn.metrics.sharpe_ratio的导入
# 在scikit-learn 1.0+版本中，sharpe_ratio已不是直接导出的函数
# 我们使用自定义的夏普比率计算函数


def sharpe_ratio(returns, risk_free_rate=0.0, periods=252):
"""计算夏普比率
    pass
returns: 收益率序列
risk_free_rate: 无风险收益率
periods: 一年的交易周期数
"""


    # 兼容降级：stable_baselines3 可能未安装，提供 evaluate_policy 的回退实现
    try:
        # 优先使用 SB3 的官方评估函数



"""通用评估函数
- 若环境安装了 stable_baselines3，则调用其官方 evaluate_policy
- 否则使用轻量级回退逻辑：按 episode 运行 env，基于 model.predict 或 make_decision 选择动作

返回 (mean_reward, std_reward)
"""
                return _sb3_evaluate_policy(model, env, n_eval_episodes=n_eval_episodes)

                # 轻量级回退实现，避免引入重依赖，保证测试与基础功能可运行
                    try:
                                # 选择动作：优先使用 model.predict，其次使用策略的 make_decision，最后使用默认动作 0
                                if hasattr(model, "predict"):
                                    try:
                                            try:

                                                        obs, reward, done, _ = step_out
                                                    elif isinstance(step_out, (list, tuple)) and len(step_out) == 5:
                                                        obs, reward, terminated, truncated, _ = step_out
                                                        steps += 1
totals.append(total)



                                                        # 统一日志


                                                        class RewardMechanism:
"""
多重奖励机制类，支持多种奖励函数的组合和动态权重调整
"""

                                                            def __init__(self):
                                                                self.reward_functions = []
                                                                self.weights = []
                                                                self.base_weights = []
                                                                self.market_environment = None  # 市场环境评估结果

                                                                def add_reward_function(self, func: Callable, weight: float = 1.0):
"""
添加奖励函数及其权重
"""
self.reward_functions.append(func)
self.weights.append(weight)
self.base_weights.append(weight)  # 保存基础权重

                                                                    def set_market_environment(self, environment: Dict):
"""
设置当前市场环境
"""
                                                                        self.market_environment = environment
self._adjust_weights_based_on_environment()

                                                                        def _adjust_weights_based_on_environment(self):
"""
根据市场环境动态调整奖励权重
"""
                                                                            if not self.market_environment:
return


                                                                                # 根据市场环境调整权重
                                                                                for i, func_name in enumerate([func.__name__ for func in self.reward_functions]):
                                                                                    if "return" in func_name:
                                                                                        # 趋势强时增加收益率权重
                                                                                        self.weights[i] = self.base_weights[i] * (1 + trend_strength)
                                                                                    elif "sharpe" in func_name:
                                                                                        # 波动大时增加夏普比率权重
                                                                                    elif "drawdown" in func_name:
                                                                                        # 流动性低时增加回撤惩罚权重
                                                                                        self.weights[i] = self.base_weights[i] * (1 + (1 - liquidity))

                                                                                        # 归一化权重
                                                                                            self.weights = [w / total_weight for w in self.weights]

                                                                                            def calculate_reward(self, *args, **kwargs) -> float:
"""
计算组合奖励
"""
                                                                                                    try:
                                                                                                        except Exception as e:
return total_reward


                                                                                                            class ParameterOptimizer:
"""
参数优化器类，支持多种优化算法，包括改进型遗传算法
"""

                                                                                                                def __init__(self, env_creator, strategy_creator, param_space: Dict, n_jobs: int = 1):
                                                                                                                    self.env_creator = env_creator  # 环境创建函数
                                                                                                                    self.strategy_creator = strategy_creator  # 策略创建函数
                                                                                                                    self.param_space = param_space  # 参数空间
                                                                                                                    self.n_jobs = n_jobs
                                                                                                                    self.best_params = None
                                                                                                                    self.best_score = -np.inf
                                                                                                                    self.no_improvement_count = 0  # 用于早期停止
                                                                                                                    self.max_no_improvement = 10  # 最大无改进代数

                                                                                                                    def run_optimization(
self,
                                                                                                                        generations: int = 50,
                                                                                                                        population_size: int = 20,
                                                                                                                        initial_mutation_rate: float = 0.1,
                                                                                                                        elitism_rate: float = 0.2,
                                                                                                                        selection_method: str = "tournament",
                                                                                                                        evaluate_individual_func: Optional[Callable[[Dict], float]] = None,
):
"""
改进型遗传算法优化参数
:param generations: 进化代数
:param population_size: 种群大小
:param initial_mutation_rate: 初始变异率
:param elitism_rate: 精英保留比例
:param selection_method: 选择方法: 'tournament' 或 'rank'
:param tournament_size: 锦标赛规模
:param evaluate_individual_func: (可选) 外部评估函数
:return: 最优参数
"""
                                                                                                                            # 确定评估函数
                                                                                                                            for generation in range(generations):
                                                                                                                                # 动态调整变异率
                                                                                                                                    elites[i] = self._mutate_individual(elites[i], current_mutation_rate * 0.5)  # 变异率减半

                                                                                                                                    # 选择父母
scores,
population_size - elitism_count,

                                                                                                                                    # 交叉和变异
                                                                                                                                    if current_best_score > self.best_score + 1e-6:  # 微小改进也算
                                                                                                                                    self.best_score = current_best_score
                                                                                                                                    self.best_params = current_best_params
                                                                                                                                    self.no_improvement_count = 0
logger.info(
f"Generation {generation}: New best score {self.best_score:.4f} with params {self.best_params}"
)
                                                                                                                                else:
                                                                                                                                    self.no_improvement_count += 1
logger.info(f"Generation {generation}: No improvement. Count: {self.no_improvement_count}")

                                                                                                                                    # 早期停止检查
                                                                                                                                    if self.no_improvement_count >= self.max_no_improvement:
logger.info(f"Early stopping after {generation} generations due to no improvement")
break

return self.best_params

                                                                                                                                        def _initialize_population(self, size: int) -> List[Dict]:
"""
初始化参数种群，采用分层采样提高多样性
"""
boundary_params.append({name: high})
                                                                                                                                                # 合并边界参数
                                                                                                                                                for i in range(min(size, len(boundary_params))):
population.append(boundary_params[i])
                                                                                                                                                    # 随机生成其余参数
                                                                                                                                                            if isinstance(low, int) and isinstance(high, int):
                                                                                                                                                            else:
                                                                                                                                                                # 采用正态分布采样，增加中间值的概率
                                                                                                                                                                # 确保在范围内
population.append(params)
return population

                                                                                                                                                                def _evaluate_population(self, population: List[Dict], evaluate_func: Callable[[Dict], float]) -> List[float]:
"""
评估整个种群的适应度。

Args:
population (List[Dict]): 种群列表。
evaluate_func (Callable[[Dict], float]): 用于评估单个个体的函数。

Returns:
List[float]: 种群中每个个体的适应度分数列表。
"""
from concurrent.futures import ThreadPoolExecutor, as_completed

                                                                                                                                                                                with ThreadPoolExecutor(max_workers=self.n_jobs) as executor:
                                                                                                                                                                                    # 提交所有评估任务

                                                                                                                                                                                    # 创建一个映射，以便按原始顺序返回结果

                                                                                                                                                                                            except Exception as e:
                                                                                                                                                                                                logger.error(f"Error evaluating individual {individual}: {e}", exc_info=True)
                                                                                                                                                                                                individual_to_fitness[str(individual)] = -float("inf")

                                                                                                                                                                                                # 按原始种群顺序组装结果
                                                                                                                                                                                                for ind in population:
results.append(individual_to_fitness.get(str(ind), -float("inf")))
                                                                                                                                                                                                else:
                                                                                                                                                                                                    # 单线程执行
                                                                                                                                                                                                    for individual in population:
                                                                                                                                                                                                        try:
results.append(evaluate_func(individual))
                                                                                                                                                                                                            except Exception as e:
                                                                                                                                                                                                                logger.error(f"Error evaluating individual {individual}: {e}", exc_info=True)
results.append(-float("inf"))
return results

                                                                                                                                                                                                                def _evaluate_individual(self, params: Dict) -> float:
"""
评估单个个体的适应度
"""
                                                                                                                                                                                                                    try:
                                                                                                                                                                                                                        # 创建环境和策略

                                                                                                                                                                                                                        # 评估策略
return mean_reward
                                                                                                                                                                                                                        except Exception as e:
logger.error(f"Error evaluating individual with params {params}: {e}")
return -np.inf  # 错误情况下返回最低分

                                                                                                                                                                                                                            def _select_parents(
self,
population: List[Dict],
scores: List[float],
num_parents: int,
                                                                                                                                                                                                                                method: str = "tournament",
                                                                                                                                                                                                                                tournament_size: int = 3,
) -> List[Dict]:
"""
根据适应度选择父母
:param method: 选择方法: 'tournament' 或 'rank'
:param tournament_size: 锦标赛规模
:return: 选中的父母列表
"""
                                                                                                                                                                                                                                        # 锦标赛选择
                                                                                                                                                                                                                                        for _ in range(num_parents):
                                                                                                                                                                                                                                            # 随机选择 tournament_size 个个体
                                                                                                                                                                                                                                            # 找出其中得分最高的
                                                                                                                                                                                                                                        elif method == "rank":
                                                                                                                                                                                                                                            # 排名选择
                                                                                                                                                                                                                                            else:
                                                                                                                                                                                                                                                # 默认使用锦标赛选择
raise ValueError(f"Unsupported selection method: {method}")
return parents

                                                                                                                                                                                                                                                def _crossover_and_mutate(self, parents: List[Dict], population_size: int, mutation_rate: float) -> List[Dict]:
"""
交叉和变异操作
"""
                                                                                                                                                                                                                                                        # 随机选择两个父母
                                                                                                                                                                                                                                                        parent1, parent2 = random.sample(parents, 2)

                                                                                                                                                                                                                                                        # 均匀交叉
offspring.append(child)

return offspring

                                                                                                                                                                                                                                                        def _uniform_crossover(self, parent1: Dict, parent2: Dict) -> Dict:
"""
均匀交叉操作
"""
                                                                                                                                                                                                                                                                child[name] = parent1[name]
                                                                                                                                                                                                                                                            else:
                                                                                                                                                                                                                                                                child[name] = parent2[name]
return child

                                                                                                                                                                                                                                                                def _mutate_individual(self, individual: Dict, mutation_rate: float) -> Dict:
"""
对个体进行变异操作
"""
                                                                                                                                                                                                                                                                        low, high = self.param_space[name]
return mutated

                                                                                                                                                                                                                                                                            def _adjust_mutation_rate(self, initial_rate: float, generation: int, max_generations: int) -> float:
"""
动态调整变异率
初期高变异率探索，后期低变异率 exploitation
"""
                                                                                                                                                                                                                                                                                # 线性衰减
return initial_rate * (1 - generation / max_generations)

                                                                                                                                                                                                                                                                                def _apply_constraints(self, individual: Dict) -> Dict:
"""
应用参数约束
"""
                                                                                                                                                                                                                                                                                        if isinstance(low, int) and isinstance(high, int):
                                                                                                                                                                                                                                                                                            constrained[name] = round(constrained[name])
                                                                                                                                                                                                                                                                                            constrained[name] = max(low, min(high, constrained[name]))
return constrained

                                                                                                                                                                                                                                                                                            def _check_early_stopping(self) -> bool:
"""
检查是否需要早期停止
"""
                                                                                                                                                                                                                                                                                                return self.no_improvement_count >= self.max_no_improvement

                                                                                                                                                                                                                                                                                                def _save_best_params(self, file_path: str):
"""
保存最佳参数和版本信息到文件
"""
                                                                                                                                                                                                                                                                                                    if self.best_params is None:
return


"best_params": self.best_params,
"metadata": {
"best_score": self.best_score,
},
}

                                                                                                                                                                                                                                                                                                        try:
                                                                                                                                                                                                                                                                                                            with open(file_path, "w") as f:
logger.info(f"Best parameters saved to {file_path}")
                                                                                                                                                                                                                                                                                                                except Exception as e:
logger.error(f"Error saving best parameters to {file_path}: {e}")
