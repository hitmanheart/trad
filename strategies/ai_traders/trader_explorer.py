import logging
from typing import Any

import gymnasium as gym
import numpy as np
import pandas as pd
from gymnasium import spaces
from stable_baselines3 import SAC
from stable_baselines3.common.evaluation import evaluate_policy

from strategies.ai_traders.ai_base_trader import BaseEnvTrader

logger = logging.getLogger(__name__)


class ExplorerTradingEnv(gym.Env):
    """为探索性交易设计的环境，可能包含更强的随机性或独特的奖励机制。"""

    def __init__(self, data: pd.DataFrame, initial_balance: float = 100000, window_size: int = 30):
        super().__init__()
        self.data = data
        self.initial_balance = initial_balance
        self.window_size = window_size

        # 观察空间: [账户余额, 持有股份, 窗口内历史价格]
        self.observation_space = spaces.Box(
            low=0,
            high=np.inf,
            shape=(self.window_size + 2,),
            dtype=np.float32,
        )
        # 动作空间: 0: 持有, 1: 买入, 2: 卖出
        self.action_space = spaces.Discrete(3)

        self.current_step = 0
        self.balance = self.initial_balance
        self.shares_held = 0.0
        self.net_worth = self.initial_balance

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        super().reset(seed=seed)
        self.current_step = self.window_size
        self.balance = self.initial_balance
        self.shares_held = 0.0
        self.net_worth = self.initial_balance
        return self._next_observation(), {}

    def _next_observation(self) -> np.ndarray:
        frame = self.data.iloc[self.current_step - self.window_size : self.current_step][
            "close"
        ].values
        obs = np.concatenate(([self.balance, self.shares_held], frame))
        return obs

    def step(self, action: int) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        current_price = self.data["close"].iloc[self.current_step]
        self._take_action(action, current_price)
        self.current_step += 1

        reward = self.net_worth - self.initial_balance  # 简单的奖励函数
        terminated = self.current_step >= len(self.data) - 1
        truncated = False

        obs = self._next_observation()
        return obs, reward, terminated, truncated, {}

    def _take_action(self, action: int, current_price: float):
        if action == 1 and self.balance > current_price:  # Buy
            self.shares_held += self.balance / current_price
            self.balance = 0
        elif action == 2 and self.shares_held > 0:  # Sell
            self.balance += self.shares_held * current_price
            self.shares_held = 0.0

        self.net_worth = self.balance + self.shares_held * current_price


class ExplorerTrader(BaseEnvTrader):
    """使用SAC算法进行探索性交易的交易员。"""

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        self.model: SAC | None = None
        self.data: pd.DataFrame | None = None

    def prepare_data(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """准备训练和推理所需的数据。"""
        # 这里应该从数据源加载真实数据，暂时使用模拟数据
        if start_date is None:
            start_date = self.config.get("data", {}).get("start_date", "2022-01-01")
        if end_date is None:
            end_date = self.config.get("data", {}).get("end_date", "2023-12-31")

        # 生成模拟数据，实际应用中应从数据源获取
        days = (pd.to_datetime(end_date) - pd.to_datetime(start_date)).days
        days = max(int(days), 2)
        dates = pd.date_range(start=start_date, periods=days)
        price = 100 + np.random.randn(days).cumsum()
        self.data = pd.DataFrame({"close": price}, index=dates)
        return self.data

    def create_environment(self, data: pd.DataFrame, **kwargs: Any) -> ExplorerTradingEnv:
        """根据准备好的数据创建交易环境。"""
        return ExplorerTradingEnv(
            data=data,
            initial_balance=self.config.get("environment", {}).get("initial_balance", 100000),
            window_size=int(self.config.get("environment", {}).get("window_size", 30)),
        )

    def train_model(self, data: pd.DataFrame, **kwargs: Any) -> SAC:
        """训练交易模型。"""
        self.env = self.create_environment(data)
        self.model = SAC("MlpPolicy", self.env, verbose=0)
        total_timesteps = kwargs.get("total_timesteps", 10000)
        logger.info(f"开始训练SAC模型，总步数: {total_timesteps}")
        assert self.model is not None
        self.model.learn(total_timesteps=total_timesteps)
        self.is_trained = True
        logger.info("SAC模型训练完成。")
        return self.model

    def _create_environment(self) -> ExplorerTradingEnv:
        """创建并返回探索性交易环境。"""
        if self.data is None:
            self.prepare_data()
        assert self.data is not None
        return ExplorerTradingEnv(
            data=self.data,
            initial_balance=self.config["environment"].get("initial_balance", 100000),
            window_size=int(self.config["environment"].get("window_size", 30)),
        )

    def train(self, total_timesteps: int = 10000, model_type: str = "SAC"):
        """训练SAC模型。"""
        self.env = self._create_environment()
        self.model = SAC("MlpPolicy", self.env, verbose=0)
        logger.info(f"开始训练 {model_type} 模型...")
        assert self.model is not None
        self.model.learn(total_timesteps=total_timesteps)
        self.is_trained = True
        logger.info("模型训练完成。")

    def predict(self, obs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """使用训练好的模型进行预测。"""
        if not self.is_trained or self.model is None:
            raise RuntimeError("模型尚未训练，无法进行预测。")
        return self.model.predict(obs, deterministic=True)

    def generate_trading_signals(self, start_date: str, end_date: str) -> pd.DataFrame:
        """生成指定时间范围内的交易信号。"""
        self.prepare_data(start_date, end_date)
        assert self.data is not None
        self.env = self._create_environment()
        obs, _info = self.env.reset()
        signals = []

        for i in range(self.env.window_size, len(self.data)):
            action, _ = self.predict(obs)
            action_int = int(np.asarray(action).item())
            obs, _, terminated, truncated, _info = self.env.step(action_int)
            signal = self._actions_to_signals(action_int, i)
            signals.append(signal)
            if terminated or truncated:
                break

        return pd.DataFrame(signals)

    def _actions_to_signals(self, action: int, step: int) -> dict[str, Any]:
        """将动作转换为交易信号。"""
        assert self.data is not None
        signal = "hold"
        if action == 1:
            signal = "buy"
        elif action == 2:
            signal = "sell"
        return {
            "date": self.data.index[step],
            "signal": signal,
            "price": float(self.data["close"].iloc[step]),
        }

    def evaluate(self, test_env: gym.Env, n_eval_episodes: int = 10) -> tuple[float, float]:
        """评估模型在测试环境下的表现。"""
        if not self.model:
            raise RuntimeError("模型未加载或未训练，无法进行评估。")
        mean_reward, std_reward = evaluate_policy(
            self.model,
            test_env,
            n_eval_episodes=n_eval_episodes,
        )
        logger.info(f"评估结果：平均奖励 {mean_reward:.2f}, 标准差 {std_reward:.2f}")
        return mean_reward, std_reward


if __name__ == "__main__":
    # 示例：进行一个简单的训练与评估流程
    def generate_dummy_data(days=500):
        dates = pd.to_datetime(pd.date_range(start="2022-01-01", periods=days))
        price = 100 + np.random.randn(days).cumsum()
        return pd.DataFrame({"close": price}, index=dates)

    # 1. 配置和初始化
    test_config = {
        "trader_id": "explorer_trader_test_001",
        "version": "1.0.0",
        "data": {
            "default_stock": "DUMMY_EXPLORER_STOCK",
            "start_date": "2022-01-01",
            "end_date": "2023-06-30",
        },
        "environment": {"window_size": 30, "initial_balance": 100000},
        "model_save_dir": "models/test_traders",
    }
    trader = ExplorerTrader(config=test_config)

    # 2. 数据准备
    dummy_data = generate_dummy_data()
    trader.data = dummy_data  # 直接注入数据以便测试

    # 3. 模型训练
    logger.info("--- 开始模型训练 ---")
    trader.train(total_timesteps=1024)  # 使用较小的步数进行测试

    # 4. 生成交易信号
    logger.info("--- 开始生成交易信号 ---")
    signals_df = trader.generate_trading_signals(start_date="2022-01-01", end_date="2023-06-30")
    print(signals_df.head())

    # 5. 模型评估
    logger.info("--- 开始模型评估 ---")
    test_env = trader._create_environment()
    trader.evaluate(test_env, n_eval_episodes=5)

    # 6. 模型保存和加载
    logger.info("--- 开始模型保存和加载 ---")
    trader.save_model()

    new_trader = ExplorerTrader(config=test_config)
    new_trader.load_model()
    logger.info("模型加载成功，验证新交易员是否已训练。")
    assert new_trader.is_trained

    logger.info("ExplorerTrader 测试流程完成。")
