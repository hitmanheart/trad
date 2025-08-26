import json
import random
import time
from datetime import datetime

from copy import deepcopy
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from utils.log_config import get_logger
from core.governance.version_control import get_git_commit_hash

# 替换sklearn.metrics.sharpe_ratio的导入
# 在scikit-learn 1.0+版本中，sharpe_ratio已不是直接导出的函数
# 我们使用自定义的夏普比率计算函数


def sharpe_ratio(returns, risk_free_rate=0.0, periods=252):
    """计算夏普比率
    returns: 收益率序列
    risk_free_rate: 无风险收益率
    periods: 一年的交易周期数
    """
    excess_returns = returns - risk_free_rate
    return np.sqrt(periods) * excess_returns.mean() / excess_returns.std()


# 兼容降级：stable_baselines3 可能未安装，提供 evaluate_policy 的回退实现
try:
    # 优先使用 SB3 的官方评估函数
    from stable_baselines3.common.evaluation import evaluate_policy as _sb3_evaluate_policy  # type: ignore

    _SB3_AVAILABLE = True
except Exception:
    _SB3_AVAILABLE = False


def evaluate_policy(model, env, n_eval_episodes: int = 5):
    """通用评估函数
    - 若环境安装了 stable_baselines3，则调用其官方 evaluate_policy
    - 否则使用轻量级回退逻辑：按 episode 运行 env，基于 model.predict 或 make_decision 选择动作

    返回 (mean_reward, std_reward)
    """
    if _SB3_AVAILABLE:  # 优先走 SB3，保持行为一致
        return _sb3_evaluate_policy(model, env, n_eval_episodes=n_eval_episodes)

    # 轻量级回退实现，避免引入重依赖，保证测试与基础功能可运行
    totals = []
    for _ in range(max(1, int(n_eval_episodes))):
        try:
            obs = env.reset()
        except Exception:
            obs = None
        done = False
        steps = 0
        total = 0.0
        max_steps = int(getattr(env, "max_steps", 100))
        while not done and steps < max_steps:
            # 选择动作：优先使用 model.predict，其次使用策略的 make_decision，最后使用默认动作 0
            if hasattr(model, "predict"):
                try:
                    pred = model.predict(obs)
                    action = pred[0] if isinstance(pred, tuple) else pred
                except Exception:
                    action = 0
            elif hasattr(model, "make_decision"):
                try:
                    action = model.make_decision(obs)
                except Exception:
                    action = 0
            else:
                action = 0

            step_out = env.step(action)
            # 兼容 gym 与 gymnasium 两种返回格式
            if isinstance(step_out, (list, tuple)) and len(step_out) == 4:
                obs, reward, done, _ = step_out
            elif isinstance(step_out, (list, tuple)) and len(step_out) == 5:
                obs, reward, terminated, truncated, _ = step_out
                done = bool(terminated or truncated)
            else:
                reward = 0.0
                done = True
            total += float(reward)
            steps += 1
        totals.append(total)

    mean = float(np.mean(totals)) if totals else 0.0
    std = float(np.std(totals)) if totals else 0.0
    return mean, std




# 统一日志
logger = get_logger(__name__)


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
        environment应包含: trend_strength(0-1), volatility(0-1), liquidity(0-1)
        """
        self.market_environment = environment
        self._adjust_weights_based_on_environment()

    def _adjust_weights_based_on_environment(self):
        """
        根据市场环境动态调整奖励权重
        """
        if not self.market_environment:
            return

        trend_strength = self.market_environment.get("trend_strength", 0.5)
        volatility = self.market_environment.get("volatility", 0.5)
        liquidity = self.market_environment.get("liquidity", 0.5)

        # 根据市场环境调整权重
        for i, func_name in enumerate([func.__name__ for func in self.reward_functions]):
            if "return" in func_name:
                # 趋势强时增加收益率权重
                self.weights[i] = self.base_weights[i] * (1 + trend_strength)
            elif "sharpe" in func_name:
                # 波动大时增加夏普比率权重
                self.weights[i] = self.base_weights[i] * (1 + volatility)
            elif "drawdown" in func_name:
                # 流动性低时增加回撤惩罚权重
                self.weights[i] = self.base_weights[i] * (1 + (1 - liquidity))

        # 归一化权重
        total_weight = sum(self.weights)
        if total_weight > 0:
            self.weights = [w / total_weight for w in self.weights]

    def calculate_reward(self, *args, **kwargs) -> float:
        """
        计算组合奖励
        """
        total_reward = 0
        for func, weight in zip(self.reward_functions, self.weights):
            try:
                reward = func(*args, **kwargs)
                # 裁剪极端奖励值
                reward = max(min(reward, 1.0), -1.0)
                total_reward += weight * reward
            except Exception as e:
                logger.error(f"Error calculating reward with function {func.__name__}: {e}")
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
        tournament_size: int = 3,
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
        evaluate_func = evaluate_individual_func or self._evaluate_individual

        # 初始化种群
        population = self._initialize_population(population_size)
        elitism_count = max(1, int(population_size * elitism_rate))  # 精英个体数量

        for generation in range(generations):
            # 动态调整变异率
            current_mutation_rate = self._adjust_mutation_rate(initial_mutation_rate, generation, generations)

            # 评估种群
            scores = self._evaluate_population(population, evaluate_func)

            # 保存精英个体
            sorted_indices = np.argsort(scores)[::-1]
            elites = [deepcopy(population[i]) for i in sorted_indices[:elitism_count]]

            # 精英个体也进行轻微变异，增加多样性
            for i in range(len(elites)):
                if random.random() < 0.3:  # 30%的概率对精英进行轻微变异  # noqa: S311
                    elites[i] = self._mutate_individual(elites[i], current_mutation_rate * 0.5)  # 变异率减半

            # 选择父母
            parents = self._select_parents(
                population,
                scores,
                population_size - elitism_count,
                method=selection_method,
                tournament_size=tournament_size,
            )

            # 交叉和变异
            offspring = self._crossover_and_mutate(parents, population_size - elitism_count, current_mutation_rate)

            # 合并精英和后代
            population = elites + offspring

            # 更新最佳参数
            current_best_idx = sorted_indices[0]
            current_best_score = scores[current_best_idx]
            current_best_params = deepcopy(population[0])  # 精英中的第一个就是当前最优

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
        population = []
        # 先添加一些边界参数组合
        boundary_params = []
        for name, (low, high) in self.param_space.items():
            boundary_params.append({name: low})
            boundary_params.append({name: high})
        # 合并边界参数
        for i in range(min(size, len(boundary_params))):
            population.append(boundary_params[i])
        # 随机生成其余参数
        remaining_size = size - len(population)
        for _ in range(remaining_size):
            params = {}
            for name, (low, high) in self.param_space.items():
                if isinstance(low, int) and isinstance(high, int):
                    params[name] = random.randint(low, high)  # noqa: S311
                else:
                    # 采用正态分布采样，增加中间值的概率
                    mean = (low + high) / 2
                    std = (high - low) / 6  # 99.7%的数据在[low, high]范围内
                    param_value = random.gauss(mean, std)
                    # 确保在范围内
                    params[name] = max(low, min(high, param_value))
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
        results = []
        if self.n_jobs > 1:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=self.n_jobs) as executor:
                # 提交所有评估任务
                future_to_individual = {executor.submit(evaluate_func, ind): ind for ind in population}
                
                # 创建一个映射，以便按原始顺序返回结果
                individual_to_fitness = {}

                for future in as_completed(future_to_individual):
                    individual = future_to_individual[future]
                    try:
                        fitness = future.result()
                        individual_to_fitness[str(individual)] = fitness
                    except Exception as e:
                        logger.error(f"Error evaluating individual {individual}: {e}", exc_info=True)
                        individual_to_fitness[str(individual)] = -float('inf')
                
                # 按原始种群顺序组装结果
                for ind in population:
                    results.append(individual_to_fitness.get(str(ind), -float('inf')))
        else:
            # 单线程执行
            for individual in population:
                try:
                    results.append(evaluate_func(individual))
                except Exception as e:
                    logger.error(f"Error evaluating individual {individual}: {e}", exc_info=True)
                    results.append(-float('inf'))
        return results

    def _evaluate_individual(self, params: Dict) -> float:
        """
        评估单个个体的适应度
        """
        try:
            # 创建环境和策略
            env = self.env_creator()
            strategy = self.strategy_creator(params)

            # 评估策略
            mean_reward, _ = evaluate_policy(strategy.model, env, n_eval_episodes=5)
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
        parents = []
        if method == "tournament":
            # 锦标赛选择
            for _ in range(num_parents):
                # 随机选择 tournament_size 个个体
                tournament_indices = random.sample(range(len(population)), tournament_size)
                # 找出其中得分最高的
                best_idx = max(tournament_indices, key=lambda i: scores[i])
                parents.append(population[best_idx])
        elif method == "rank":
            # 排名选择
            sorted_indices = np.argsort(scores)[::-1]
            ranks = list(range(1, len(population) + 1))[::-1]  # 排名越高，值越大
            total_rank = sum(ranks)
            probabilities = [rank / total_rank for rank in ranks]
            # 根据概率选择
            for _ in range(num_parents):
                selected_idx = np.random.choice(sorted_indices, p=probabilities)
                parents.append(population[selected_idx])
        else:
            # 默认使用锦标赛选择
            raise ValueError(f"Unsupported selection method: {method}")
        return parents

    def _crossover_and_mutate(self, parents: List[Dict], population_size: int, mutation_rate: float) -> List[Dict]:
        """
        交叉和变异操作
        """
        offspring = []
        while len(offspring) < population_size:
            # 随机选择两个父母
            parent1, parent2 = random.sample(parents, 2)

            # 均匀交叉
            child = self._uniform_crossover(parent1, parent2)

            # 变异
            child = self._mutate_individual(child, mutation_rate)

            # 约束处理
            child = self._apply_constraints(child)

            offspring.append(child)

        return offspring

    def _uniform_crossover(self, parent1: Dict, parent2: Dict) -> Dict:
        """
        均匀交叉操作
        """
        child = {}
        for name in self.param_space:
            if random.random() < 0.5:  # noqa: S311
                child[name] = parent1[name]
            else:
                child[name] = parent2[name]
        return child

    def _mutate_individual(self, individual: Dict, mutation_rate: float) -> Dict:
        """
        对个体进行变异操作
        """
        mutated = deepcopy(individual)
        for name in self.param_space:
            if random.random() < mutation_rate:  # noqa: S311
                low, high = self.param_space[name]
                current_value = mutated[name]
                # 自适应变异步长
                range_size = high - low
                step_size = range_size * 0.1  # 基础步长为范围的10%
                # 高斯变异
                mutation = random.gauss(0, step_size)
                new_value = current_value + mutation
                # 确保在范围内
                if isinstance(low, int) and isinstance(high, int):
                    new_value = round(new_value)
                new_value = max(low, min(high, new_value))
                mutated[name] = new_value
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
        constrained = deepcopy(individual)
        for name, (low, high) in self.param_space.items():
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

        commit_hash = get_git_commit_hash()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        data_to_save = {
            "best_params": self.best_params,
            "metadata": {
                "saved_at": timestamp,
                "git_commit_hash": commit_hash,
                "best_score": self.best_score,
            },
        }

        try:
            with open(file_path, "w") as f:
                json.dump(data_to_save, f, indent=4)
            logger.info(f"Best parameters saved to {file_path}")
        except Exception as e:
            logger.error(f"Error saving best parameters to {file_path}: {e}")


class AIEvolutionaryFramework:
    """
    AI进化框架，支持策略的持续学习和进化
    """

    def __init__(self, strategy_classes: Dict, data_provider, backtest_engine):
        self.strategy_classes = strategy_classes  # 策略类字典
        self.data_provider = data_provider  # 数据提供器
        self.backtest_engine = backtest_engine  # 回测引擎
        self.strategies = {name: cls() for name, cls in strategy_classes.items()}
        self.reward_mechanism = RewardMechanism()
        self.optimizers = {}

        # 初始化默认奖励函数
        self._initialize_default_rewards()

    def _initialize_default_rewards(self):
        """
        初始化默认奖励函数
        """

        # 1. 收益率奖励 - 考虑风险调整
        def risk_adjusted_return_reward(portfolio_value, initial_balance, max_drawdown):
            return ((portfolio_value - initial_balance) / initial_balance) / (max_drawdown + 0.01)  # 避免除零

        # 2. 夏普比率奖励 - 考虑波动率和收益稳定性
        def sharpe_ratio_reward(returns, risk_free_rate=0.02):
            if len(returns) < 2:
                return 0
            return sharpe_ratio(returns, risk_free_rate=risk_free_rate)

        # 3. 最大回撤惩罚 - 非线性惩罚
        def max_drawdown_penalty(drawdown):
            return -(drawdown**2)  # 回撤越大，惩罚越严重

        # 4. 胜率奖励
        def win_rate_reward(wins, total_trades):
            if total_trades == 0:
                return 0
            return wins / total_trades

        # 5. 盈亏比奖励
        def profit_loss_ratio_reward(total_profit, total_loss):
            if total_loss == 0:
                return 1.0 if total_profit > 0 else 0
            return total_profit / abs(total_loss)

        # 添加奖励函数
        self.reward_mechanism.add_reward_function(risk_adjusted_return_reward, weight=0.3)
        self.reward_mechanism.add_reward_function(sharpe_ratio_reward, weight=0.25)
        self.reward_mechanism.add_reward_function(max_drawdown_penalty, weight=0.2)
        self.reward_mechanism.add_reward_function(win_rate_reward, weight=0.15)
        self.reward_mechanism.add_reward_function(profit_loss_ratio_reward, weight=0.1)

    def initialize_optimizer(self, strategy_name: str, param_space: Dict):
        """
        初始化特定策略的优化器
        """
        if strategy_name not in self.strategies:
            raise ValueError(f"Strategy {strategy_name} not found")

        # 创建环境和策略创建函数
        def env_creator():
            data = self.data_provider.get_latest_data()
            return self.strategies[strategy_name].create_environment(data)

        def strategy_creator(params):
            strategy = deepcopy(self.strategies[strategy_name])
            strategy.update_parameters(params)
            return strategy

        # 创建优化器
        self.optimizers[strategy_name] = ParameterOptimizer(env_creator, strategy_creator, param_space)

    def evolve_strategy(self, strategy_name: str, generations: int = 50, population_size: int = 20):
        """
        进化特定策略
        """
        if strategy_name not in self.optimizers:
            raise ValueError(f"Optimizer for strategy {strategy_name} not initialized")

        logger.info(f"Starting evolution for strategy {strategy_name}")
        start_time = time.time()

        # 运行优化
        best_params = self.optimizers[strategy_name].genetic_algorithm(generations, population_size)

        # 更新策略参数
        self.strategies[strategy_name].update_parameters(best_params)

        # 保存优化后的最佳参数
        param_file = f"{strategy_name}_best_params.json"
        self.optimizers[strategy_name]._save_best_params(param_file)

        end_time = time.time()
        logger.info(f"Evolution completed for {strategy_name} in {end_time - start_time:.2f} seconds")
        logger.info(f"Best parameters: {best_params}")

        return best_params

    def evaluate_system(self) -> Dict:
        """
        评估整个交易系统的性能
        """
        results = {}
        for name, strategy in self.strategies.items():
            data = self.data_provider.get_test_data()
            env = strategy.create_environment(data)
            mean_reward, std_reward = evaluate_policy(strategy.model, env, n_eval_episodes=10)
            results[name] = {"mean_reward": mean_reward, "std_reward": std_reward}
            logger.info(f"Strategy {name}: Mean reward {mean_reward:.2f} +/- {std_reward:.2f}")
        return results

    def add_custom_reward(self, func: Callable, weight: float = 1.0):
        """
        添加自定义奖励函数
        """
        self.reward_mechanism.add_reward_function(func, weight)
        logger.info("Added custom reward function")


# 示例用法
if __name__ == "__main__":
    # 假设我们有以下组件
    class DummyStrategy:
        def __init__(self):
            self.params = {}
            self.model = None

        def create_environment(self, data):
            # 这里应该返回实际的环境
            return None

        def update_parameters(self, params):
            self.params = params

        def save_model(self, path):
            # 保存模型的逻辑
            pass

    class DummyDataProvider:
        def get_latest_data(self):
            # 返回最新数据
            return pd.DataFrame()

        def get_test_data(self):
            # 返回测试数据
            return pd.DataFrame()

    # 初始化框架
    strategy_classes = {"stable": DummyStrategy, "trend": DummyStrategy}
    data_provider = DummyDataProvider()
    backtest_engine = None  # 实际应用中应该传入回测引擎

    framework = AIEvolutionaryFramework(strategy_classes, data_provider, backtest_engine)

    # 初始化优化器
    stable_param_space = {
        "max_drawdown": (0.05, 0.2),
        "max_position": (0.1, 0.3),
        "stop_loss": (0.03, 0.1),
        "take_profit": (0.05, 0.2),
    }
    framework.initialize_optimizer("stable", stable_param_space)

    # 进化策略
    framework.evolve_strategy("stable", generations=30, population_size=15)

    # 评估系统
    framework.evaluate_system()
