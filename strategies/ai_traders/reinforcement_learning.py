import logging

import numpy as np
import pandas as pd

from .genetic_trader import GeneticOptimizer, crossover
from .trader_stable import TradingEnv


class EvolutionManager:
    """进化管理器，负责协调多个交易员的学习和进化"""

    def __init__(self, population_size, state_size, action_size, config=None):
        self.config = config or {
            "training_rounds": 3,
            "max_history_days": 5,
            "mutation_rate": 0.1,
            "crossover_rate": 0.8,
            "population_size": 10,
            "mutation_strength": 0.05,
        }
        self.logger = logging.getLogger("EvolutionManager")
        self.traders = []
        self.best_performers = []
        self.state_size = state_size
        self.action_size = action_size
        self.population_size = population_size
        self.window_size = int(self.config.get("window_size") or 20)
        self.initial_balance = float(self.config.get("initial_balance") or 1_000_000.0)
        self._initialize_population()

    def _initialize_population(self):
        """初始化交易员种群"""
        for _ in range(self.population_size):
            trader = GeneticOptimizer(self.state_size, self.action_size, self.config.copy())
            self.traders.append(trader)
        self.logger.info(f"Initialized population with {len(self.traders)} traders.")

    def register_trader(self, trader):
        """注册交易员到进化管理器"""
        self.traders.append(trader)
        self.logger.info(f"Registered trader: {trader.__class__.__name__}")

    def evolve(self, market_data):
        """执行进化过程"""
        self.logger.info(f"Starting evolution process with {self.config['training_rounds']} rounds")

        for _ in range(self.config["training_rounds"]):
            # 1. 评估所有交易员的表现
            performances = []
            for trader in self.traders:
                performance = self.evaluate_trader(trader, market_data)
                performances.append((trader, performance))
                self.logger.info(f"Trader {trader.__class__.__name__} performance: {performance}")

            # 2. 选择表现最好的交易员
            performances.sort(key=lambda x: x[1]["fitness"], reverse=True)
            self.best_performers = performances[: self.config["population_size"] // 2]
            self.logger.info(f"Selected {len(self.best_performers)} best performers")

            # 3. 执行交叉和变异操作生成新的交易员
            new_traders = self._crossover_and_mutate()

            # 4. 替换表现最差的交易员
            self._replace_worst_traders(new_traders, market_data)

            # 5. 对所有交易员进行强化训练
            for trader in self.traders:
                self._train_trader(trader, market_data)

        self.logger.info("Evolution process completed")

    def evaluate_trader(self, trader, market_data):
        """评估交易员表现，使用推理模式代替随机动作"""
        # 为每个交易员创建一个隔离的推理环境
        eval_env = TradingEnv(
            market_data,
            window_size=self.window_size,
            initial_balance=self.initial_balance,
            trader_id=str(getattr(trader, "trader_id", trader.__class__.__name__)),
        )
        state, _ = eval_env.reset()
        done = False

        while not done:
            action = trader.predict(state)
            next_state, _, terminated, truncated, _ = eval_env.step(action)
            state = next_state
            done = terminated or truncated

        performance = eval_env.get_performance_metrics()

        # 计算适应度分数
        fitness = (
            performance["total_return"] * 0.4
            + performance["sharpe_ratio"] * 0.3
            + (1 - performance["max_drawdown"]) * 0.2
            + performance["win_rate"] * 0.1
        )
        performance["fitness"] = fitness
        return performance

    def _crossover_and_mutate(self):
        """执行交叉和变异操作"""
        new_traders = []
        parents = [p[0] for p in self.best_performers]

        for i in range(0, len(parents), 2):
            if i + 1 < len(parents) and np.random.random() < self.config["crossover_rate"]:
                parent1 = parents[i]
                parent2 = parents[i + 1]
                child1_config, child2_config = crossover(parent1.config, parent2.config)
                new_traders.append(
                    GeneticOptimizer(self.state_size, self.action_size, child1_config)
                )
                new_traders.append(
                    GeneticOptimizer(self.state_size, self.action_size, child2_config)
                )
            else:
                # 复制父代
                new_traders.append(self._clone_trader(parents[i]))
                if i + 1 < len(parents):
                    new_traders.append(self._clone_trader(parents[i + 1]))

        # 变异操作
        for trader in new_traders:
            if np.random.random() < self.config["mutation_rate"]:
                trader.mutate(
                    self.config["mutation_rate"],
                    self.config.get("mutation_strength", 0.1),
                )

        return new_traders

    def _clone_trader(self, trader):
        """克隆交易员"""
        return trader.__class__(trader.state_size, trader.action_size, trader.config.copy())

    def _replace_worst_traders(self, new_traders, market_data):
        """替换表现最差的交易员"""
        # 按表现排序
        self.traders.sort(key=lambda x: self.evaluate_trader(x, market_data)["fitness"])

        # 替换最差的交易员
        num_to_replace = min(len(new_traders), len(self.traders))
        self.traders[:num_to_replace] = new_traders[:num_to_replace]
        self.logger.info(f"Replaced {num_to_replace} worst performing traders.")

    def _train_trader(self, trader, market_data, episodes=10):
        """使用强化学习训练单个交易员"""
        self.logger.info(f"Starting training for trader: {trader.__class__.__name__}")
        train_env = TradingEnv(
            market_data,
            window_size=self.window_size,
            initial_balance=self.initial_balance,
            trader_id=str(getattr(trader, "trader_id", trader.__class__.__name__)),
        )

        for e in range(episodes):
            state, _ = train_env.reset()
            total_reward = 0
            done = False
            while not done:
                action = trader.act(state)  # Use act for exploration during training
                next_state, reward, terminated, truncated, _ = train_env.step(action)
                done = terminated or truncated
                trader.remember(state, action, reward, next_state, done)
                state = next_state
                total_reward += reward

                if done:
                    trader.update_target_model()
                    self.logger.info(f"Episode: {e + 1}/{episodes}, Total Reward: {total_reward}")

            # 每轮结束后进行经验回放
            if len(trader.memory) > trader.config.get("batch_size", 32):
                trader.replay()

        self.logger.info(f"Training finished for trader: {trader.__class__.__name__}")


# 测试代码
if __name__ == "__main__":
    # 1. 设置环境和配置
    dates = pd.to_datetime(pd.date_range(start="2023-01-01", periods=200))
    market_data = pd.DataFrame(
        {
            "open": np.random.uniform(100, 200, size=len(dates)),
            "high": np.random.uniform(105, 210, size=len(dates)),
            "low": np.random.uniform(95, 195, size=len(dates)),
            "close": np.random.uniform(100, 205, size=len(dates)),
            "volume": np.random.uniform(1e6, 5e6, size=len(dates)),
        },
        index=dates,
    )

    # 添加缺失的技术指标以进行测试
    features_to_add = [
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "macd",
        "macdsignal",
        "macdhist",
        "rsi14",
        "slowk",
        "slowd",
        "fastj",
        "upperband",
        "middleband",
        "lowerband",
        "volume_ma5",
        "volume_ma10",
        "news_impact",
        "policy_impact",
    ]
    for feature in features_to_add:
        market_data[feature] = np.random.rand(len(dates)) * 10

    # 实例化一个环境以获取 state_size 和 action_size
    temp_env = TradingEnv(
        market_data,
        window_size=20,
        initial_balance=1_000_000.0,
        trader_id="test",
    )
    obs_shape = getattr(temp_env.observation_space, "shape", None)
    assert obs_shape is not None and len(obs_shape) > 0
    state_size = int(obs_shape[0])
    action_n = getattr(temp_env.action_space, "n", None)
    assert action_n is not None
    action_size = int(action_n)

    # 进化管理器配置
    evo_config = {
        "population_size": 10,
        "mutation_rate": 0.15,
        "mutation_strength": 0.05,
        "crossover_rate": 0.7,
        "training_rounds": 2,  # 每代进化后训练轮次
    }

    # 2. 初始化进化管理器
    evo_manager = EvolutionManager(
        population_size=evo_config["population_size"],
        state_size=state_size,
        action_size=action_size,
        config=evo_config,
    )

    # 3. 执行进化循环
    num_generations = 3
    for gen in range(num_generations):
        evo_manager.logger.info(
            f"--- Starting Evolution Generation {gen + 1}/{num_generations} ---",
        )

        # 执行进化：评估、选择、交叉、变异、训练
        evo_manager.evolve(market_data)

        # 打印当前最佳表现者
        if evo_manager.best_performers:
            best_trader, best_performance = evo_manager.best_performers[0]
            evo_manager.logger.info(
                f"Generation {gen + 1} Best Performer Fitness: {best_performance['fitness']:.4f}",
            )

    evo_manager.logger.info("--- Evolution process finished ---")

    # 4. 最终评估最佳交易员
    if evo_manager.best_performers:
        _, final_best_performance = evo_manager.best_performers[0]
        evo_manager.logger.info("\n--- Final Best Trader Performance ---")
        for key, value in final_best_performance.items():
            evo_manager.logger.info(f"{key.replace('_', ' ').title()}: {value}")
