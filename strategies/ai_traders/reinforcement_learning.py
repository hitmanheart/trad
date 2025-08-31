import numpy as np
import pandas as pd

# 尝试导入 TensorFlow；若不可用则进入轻量级 Numpy 回退实现
try:
    from tensorflow.keras import layers, models, optimizers  # type: ignore

    TF_AVAILABLE = True
except Exception:  # 宽松兜底，任何导入异常都视为不可用
    layers = models = optimizers = None  # 占位，防止名称未定义
    TF_AVAILABLE = False

from core.logging.log_config import get_logger

from .genetic_trader import GeneticTrader
from .trader_stable import TradingEnv


class EvolutionManager:
    """
    进化管理器：负责协调多个交易员的学习和进化
    """

    def __init__(self, state_size, action_size, config=None):
        self.config = config or {
            "training_rounds": 3,  # 每日训练轮数
            "max_history_days": 5,  # 使用多少天的历史数据
            "population_size": 5,  # 交易员群体大小
            "mutation_rate": 0.1,  # 变异率
            "crossover_rate": 0.8,  # 交叉率
        }
        self.logger = get_logger("EvolutionManager")
        self.traders = []
        self.best_performers = []
        self.state_size = state_size
        self.action_size = action_size
        self._initialize_population()

    def _initialize_population(self):
        """
        初始化交易员种群
        """
        population_size = self.config.get("population_size", 5)
        for _ in range(population_size):
            trader = GeneticTrader(self.state_size, self.action_size)
            self.register_trader(trader)
        self.logger.info(f"Initialized population with {len(self.traders)} traders.")

    def register_trader(self, trader):
        """
        注册交易员到进化管理器
        """
        self.traders.append(trader)
        self.logger.info(f"Registered trader: {trader.__class__.__name__}")

    def evolve(self, market_data):
        """
        执行进化过程
        """
        self.logger.info(f"Starting evolution process with {self.config['training_rounds']} rounds")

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
        self.logger.info(f"Generated {len(new_traders)} new traders through crossover and mutation")

        # 4. 替换表现最差的交易员
        self._replace_worst_traders(new_traders, market_data)

        # 5. 对所有交易员进行强化训练
        for trader in self.traders:
            self._train_trader(trader, market_data)

        self.logger.info("Evolution process completed")

    def evaluate_trader(self, trader, market_data):
        """
        评估交易员表现，使用模拟回测代替随机值。
        """
        # 为每个交易员创建一个隔离的模拟环境
        # 注意：这里的 `TradingEnv` 需要能够接收外部市场数据进行初始化
        sim_env = TradingEnv(market_data)

        # 执行回测
        obs, _ = sim_env.reset()
        done = False
        while not done:
            action = trader.act(obs)
            obs, reward, terminated, truncated, info = sim_env.step(action)
            done = terminated or truncated

        # 从环境中提取真实的性能指标
        performance = sim_env.get_performance_metrics()

        # 计算适应度
        fitness = (
            performance["profitability"] * 0.4
            + performance["risk_adjusted_return"] * 0.3
            + (1 - performance["max_drawdown"]) * 0.2
            + performance["win_rate"] * 0.1
        )
        performance["fitness"] = fitness

        return performance

    def _crossover_and_mutate(self):
        """
        执行交叉和变异操作
        """
        from .genetic_trader import crossover  # 延迟导入

        new_traders = []

        # 交叉操作
        for i in range(0, len(self.best_performers), 2):
            if i + 1 < len(self.best_performers) and np.random.random() < self.config["crossover_rate"]:
                parent1 = self.best_performers[i][0]
                parent2 = self.best_performers[i + 1][0]
                # 使用从 genetic_trader 导入的 crossover 函数
                child = crossover(parent1, parent2)
                new_traders.append(child)
            else:
                # 如果没有足够的父代或交叉概率不足，则复制父代
                if i < len(self.best_performers):
                    new_traders.append(self._clone_trader(self.best_performers[i][0]))

        # 变异操作
        for trader in new_traders:
            if np.random.random() < self.config["mutation_rate"]:
                trader.mutate(self.config["mutation_rate"], self.config.get("mutation_strength", 0.1))

        return new_traders

    def _crossover(self, parent1, parent2):
        """
        交叉操作
        """
        # 简化的交叉逻辑，实际应用中应该根据具体的交易员属性进行交叉
        child1_config = parent1.config.copy()
        child2_config = parent2.config.copy()

        # 交换部分配置参数
        for key in list(child1_config.keys()):
            if np.random.random() < 0.5:
                child1_config[key], child2_config[key] = child2_config[key], child1_config[key]

        # 创建新的交易员实例
        child1 = parent1.__class__(child1_config)
        child2 = parent2.__class__(child2_config)

        return child1, child2

    def _mutate(self, trader):
        """
        变异操作
        """
        # 随机修改一些配置参数
        for key in trader.config:
            if np.random.random() < 0.1:
                if isinstance(trader.config[key], float):
                    trader.config[key] *= np.random.uniform(0.8, 1.2)
                elif isinstance(trader.config[key], int):
                    trader.config[key] = max(1, int(trader.config[key] * np.random.uniform(0.8, 1.2)))

        return trader

    def _clone_trader(self, trader):
        """
        克隆交易员
        """
        return trader.__class__(trader.state_size, trader.action_size, trader.config.copy())

    def _replace_worst_traders(self, new_traders, market_data):
        """
        替换表现最差的交易员
        """
        # 按表现排序
        self.traders.sort(key=lambda x: self.evaluate_trader(x, market_data)["fitness"], reverse=True)

        # 替换最差的交易员
        num_to_replace = min(len(new_traders), len(self.traders) // 2)
        self.traders[-num_to_replace:] = new_traders[:num_to_replace]

    def _train_trader(self, trader, market_data, episodes=10):
        """
        使用强化学习训练单个交易员。
        """
        self.logger.info(f"Starting training for trader: {trader.__class__.__name__}")

        # 为训练创建一个新的环境实例
        train_env = TradingEnv(market_data)

        for e in range(episodes):
            state, _ = train_env.reset()
            state = np.reshape(state, [1, trader.state_size])

            done = False
            total_reward = 0

            while not done:
                action = trader.act(state)
                next_state, reward, terminated, truncated, _ = train_env.step(action)
                next_state = np.reshape(next_state, [1, trader.state_size])
                done = terminated or truncated

                trader.remember(state, action, reward, next_state, done)

                state = next_state
                total_reward += reward

                if done:
                    trader.update_target_model()
                    self.logger.info(f"Episode: {e + 1}/{episodes}, Total Reward: {total_reward}")

            # 每轮结束后进行经验回放
            if len(trader.memory) > trader.config["batch_size"]:
                trader.replay()

        self.logger.info(f"Training finished for trader: {trader.__class__.__name__}")


# 测试代码
if __name__ == "__main__":
    from .genetic_trader import GeneticTrader  # 延迟导入

    # 1. 设置环境和配置
    # 创建模拟市场数据
    dates = pd.date_range(start="2023-01-01", end="2023-03-31", freq="D")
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

    # 添加缺失的技术指标列以进行测试
    missing_features = [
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
    for feature in missing_features:
        market_data[feature] = 0.0

    # 实例化一个环境以获取 state_size 和 action_size
    temp_env = TradingEnv(market_data)
    state_size = temp_env.observation_space.shape[0] * temp_env.observation_space.shape[1]
    action_size = temp_env.action_space.n

    # 进化管理器配置
    evo_config = {
        "population_size": 10,
        "mutation_rate": 0.15,
        "mutation_strength": 0.05,
        "crossover_rate": 0.7,
        "training_rounds": 1,  # 每代进化后训练一次
    }

    # 2. 初始化进化管理器，种群会自动创建
    evo_manager = EvolutionManager(state_size, action_size, config=evo_config)

    # 3. 执行进化循环
    num_generations = 5
    for gen in range(num_generations):
        evo_manager.logger.info(f"--- Starting Generation {gen + 1}/{num_generations} ---")

        # 执行进化（评估、选择、交叉、变异、训练）
        evo_manager.evolve(market_data)

        # 打印当前最佳表现者
        if evo_manager.best_performers:
            best_trader, best_performance = evo_manager.best_performers[0]
            evo_manager.logger.info(f"Generation {gen + 1} Best Performer Fitness: {best_performance['fitness']:.4f}")

    evo_manager.logger.info("--- Evolution process finished ---")

    # 4. 最终评估最佳交易员
    final_best_trader = evo_manager.traders[0]
    final_performance = evo_manager.evaluate_trader(final_best_trader, market_data)

    evo_manager.logger.info("\n--- Final Best Trader Performance ---")
    for key, value in final_performance.items():
        evo_manager.logger.info(f"{key.replace('_', ' ').title()}: {value}")
