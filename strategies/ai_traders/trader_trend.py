import json
import os

from datetime import datetime
from typing import Dict, Tuple

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from environments.trading_env import TradingEnv  # Assuming a generic TradingEnv exists
from stable_baselines3 import PPO, SAC
from stable_baselines3.common.evaluation import evaluate_policy

from core.logging.log_config import get_logger
from core.trading.base_trader import BaseEnvTrader
from core.utils.version_control import get_git_commit_hash
from models.pnl_analysis import PnLAnalyser

logger = get_logger(__name__)

# --- Helper Classes (Environment and Model Architectures) ---


class TrendTradingEnv(TradingEnv):
    """
    专为趋势跟踪策略设计的交易环境。
    """

    # Note: This class is simplified for integration.
    # The original complex logic with RiskManager should be refactored if needed.


class ConvLSTMFeatureExtractor(nn.Module):
    """Convolutional LSTM feature extractor for time series data"""

    def __init__(self, observation_space, features_dim: int = 128):
        super().__init__()
        self.window_size = observation_space.shape[1]
        self.feature_dim = observation_space.shape[2]
        self.features_dim = features_dim

        self.conv1 = nn.Conv1d(in_channels=self.feature_dim, out_channels=32, kernel_size=3, padding=1)
        self.lstm = nn.LSTM(input_size=32, hidden_size=64, num_layers=2, batch_first=True)
        self.fc = nn.Linear(64, features_dim)

    def forward(self, observations: torch.Tensor) -> torch.Tensor:
        # observations shape: (batch_size, window_size, feature_dim)
        x = observations.permute(0, 2, 1)  # (batch_size, feature_dim, window_size)
        x = torch.relu(self.conv1(x))
        x = x.permute(0, 2, 1)  # (batch_size, window_size, 32)
        _, (hidden, _) = self.lstm(x)
        x = hidden[-1]
        x = torch.relu(self.fc(x))
        return x


# --- Main Trader Class ---


class TrendTrader(BaseEnvTrader):
    """
    基于趋势跟踪的AI交易员，使用PPO或SAC模型。
    """

    def __init__(self, trader_id: str, version: str, config_path: str):
        """
        初始化趋势交易员。
        """
        super().__init__(trader_id, version, config_path)
        self.model = None
        self.is_trained = False
        logger.info(f"趋势交易员 {self.trader_id} (版本: {self.version}) 已初始化。")

    def _create_environment(self) -> TrendTradingEnv:
        """创建并返回趋势交易环境。"""
        env_config = self.config.get("environment", {})
        return TrendTradingEnv(
            data=self.data,
            window_size=env_config.get("window_size", 60),
            initial_balance=env_config.get("initial_balance", 100000),
            risk_manager=None,  # To be replaced by governance/risk management modules
            trader_id=self.trader_id,
        )

    def train(self, total_timesteps: int = 20000, model_type: str = "PPO"):
        """训练AI模型。"""
        self.env = self._create_environment()

        model_config = self.config["models"][model_type]
        policy_kwargs = model_config.get("policy_kwargs", {})

        if (
            "features_extractor_class" in policy_kwargs
            and policy_kwargs["features_extractor_class"] == "ConvLSTMFeatureExtractor"
        ):
            policy_kwargs["features_extractor_class"] = ConvLSTMFeatureExtractor

        model_class = {"PPO": PPO, "SAC": SAC}.get(model_type)
        if not model_class:
            raise ValueError(f"不支持的模型类型: {model_type}")

        self.model = model_class(
            model_config["policy"],
            self.env,
            verbose=model_config.get("verbose", 0),
            tensorboard_log=f"./logs/{self.trader_id}/",
            policy_kwargs=policy_kwargs,
        )

        logger.info(f"开始训练 {model_type} 模型...")
        self.model.learn(total_timesteps=total_timesteps)
        self.is_trained = True
        logger.info("模型训练完成。")

    def predict(self, obs: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """使用训练好的模型进行预测。"""
        if not self.is_trained or self.model is None:
            raise RuntimeError("模型尚未训练，无法进行预测。")
        return self.model.predict(obs, deterministic=True)

    def generate_trading_signals(self, start_date: str, end_date: str) -> pd.DataFrame:
        """生成指定时间范围内的交易信号。"""
        self.prepare_data(self.config["data"]["default_stock"], start_date, end_date)
        self.env = self._create_environment()
        obs = self.env.reset()

        signals = []
        for i in range(len(self.data) - self.env.window_size):
            action, _ = self.predict(obs)
            signals.append(self._actions_to_signals(action, i))
            obs, _, done, _ = self.env.step(action)
            if done:
                break

        return pd.DataFrame(signals)

    def _actions_to_signals(self, action: np.ndarray, step: int) -> Dict:
        """将模型动作转换为标准交易信号格式。"""
        date = self.data.index[step + self.env.window_size]
        price = self.data["close"].iloc[step + self.env.window_size]
        signal_map = {0: "HOLD", 1: "BUY", 2: "SELL"}
        signal_type = signal_map.get(action.item(), "HOLD")

        return {
            "date": date,
            "signal": signal_type,
            "price": price,
            "trader_id": self.trader_id,
            "version": self.version,
        }

    def _get_model_path(self) -> str:
        """获取模型文件的保存路径。"""
        models_dir = self.config.get("model_save_dir", "models/ai_traders")
        os.makedirs(models_dir, exist_ok=True)
        return os.path.join(models_dir, f"{self.trader_id}_{self.version}.zip")

    def save_model(self):
        """保存训练好的模型及元数据。"""
        if not self.is_trained or self.model is None:
            logger.warning("模型尚未训练，无法保存。")
            return

        model_path = self._get_model_path()
        self.model.save(model_path)

        metadata = {
            "trader_id": self.trader_id,
            "version": self.version,
            "train_end_time": datetime.now().isoformat(),
            "git_commit_hash": get_git_commit_hash(),
            "config": self.config,
        }
        with open(model_path + ".meta", "w") as f:
            json.dump(metadata, f, indent=4)

        logger.info(f"模型已保存至 {model_path}")

    def load_model(self):
        """加载预训练模型及元数据。"""
        model_path = self._get_model_path()
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"模型文件未找到: {model_path}")

        with open(model_path + ".meta") as f:
            metadata = json.load(f)

        if metadata["version"] != self.version:
            logger.warning(f"加载的模型版本 ({metadata['version']}) 与交易员版本 ({self.version}) 不匹配。")

        model_type = self.config["models"]["default_model_type"]
        model_class = {"PPO": PPO, "SAC": SAC}.get(model_type)
        if not model_class:
            raise ValueError(f"不支持的模型类型: {model_type}")

        self.model = model_class.load(model_path)
        self.is_trained = True
        logger.info(f"模型已从 {model_path} 加载。")

    def evaluate(self, test_env: TrendTradingEnv, n_eval_episodes: int = 10) -> Tuple[float, float]:
        """评估模型性能。"""
        if not self.is_trained or self.model is None:
            raise RuntimeError("模型尚未训练，无法评估。")
        mean_reward, std_reward = evaluate_policy(self.model, test_env, n_eval_episodes=n_eval_episodes)
        logger.info(f"评估结果: 平均奖励 = {mean_reward:.2f} +/- {std_reward:.2f}")
        return mean_reward, std_reward

    def analyze_performance(self, signals: pd.DataFrame):
        """分析交易信号的性能。"""
        if signals.empty:
            logger.warning("交易信号为空，无法进行性能分析。")
            return

        initial_balance = self.config["environment"].get("initial_balance", 100000)
        analyser = PnLAnalyser(initial_balance)
        pnl_df = analyser.calculate_pnl(signals)

        logger.info("--- 性能分析 ---")
        logger.info(f"最终资产: {pnl_df['portfolio_value'].iloc[-1]:.2f}")
        logger.info(f"总回报率: {((pnl_df['portfolio_value'].iloc[-1] / initial_balance) - 1) * 100:.2f}%")


if __name__ == "__main__":
    # 模拟运行和测试
    def generate_dummy_data(days=500):
        dates = pd.to_datetime(pd.date_range(start="2022-01-01", periods=days, freq="D"))
        price = 100 + np.cumsum(np.random.randn(days) * 2)
        volume = np.random.randint(100000, 500000, size=days)
        return pd.DataFrame(
            {
                "open": price - np.abs(np.random.randn(days)),
                "high": price + np.abs(np.random.randn(days) * 2),
                "low": price - np.abs(np.random.randn(days) * 2),
                "close": price,
                "volume": volume,
            },
            index=dates,
        )

    # 1. 配置和初始化
    trader_config = {
        "trader_id": "trend_trader_test_001",
        "version": "1.0.0",
        "data": {"default_stock": "DUMMY_STOCK", "start_date": "2022-01-01", "end_date": "2023-06-30"},
        "environment": {"window_size": 60, "initial_balance": 100000},
        "models": {
            "default_model_type": "PPO",
            "PPO": {
                "policy": "MlpPolicy",
                "verbose": 0,
                "policy_kwargs": {
                    "features_extractor_class": "ConvLSTMFeatureExtractor",
                    "features_extractor_kwargs": {"features_dim": 128},
                },
            },
            "SAC": {"policy": "MlpPolicy", "verbose": 0},
        },
        "model_save_dir": "models/test_traders",
    }

    trader = TrendTrader(config=trader_config)
    dummy_data = generate_dummy_data()

    # 模拟 DataLoader
    from unittest.mock import patch

    with patch("common.data_loader.DataLoader.get_stock_data", return_value=dummy_data):
        # 2. 数据准备
        trader.prepare_data(
            stock_code=trader.config["data"]["default_stock"],
            start_date=trader.config["data"]["start_date"],
            end_date=trader.config["data"]["end_date"],
        )

        # 3. 模型训练
        logger.info("--- 开始模型训练 ---")
        trader.train(total_timesteps=2048)  # 使用较小的步数进行测试

        # 4. 生成交易信号
        logger.info("--- 开始生成交易信号 ---")
        signals_df = trader.generate_trading_signals(start_date="2023-07-01", end_date="2023-08-01")
        logger.info(f"生成了 {len(signals_df)} 个交易信号:")
        print(signals_df.head())

        # 5. 模型评估
        logger.info("--- 开始模型评估 ---")
        test_env = trader._create_environment()  # 使用现有数据创建测试环境
        trader.evaluate(test_env, n_eval_episodes=5)

        # 6. 模型保存和加载
        logger.info("--- 开始模型保存和加载 ---")
        trader.save_model()

        new_trader = TrendTrader(config=trader_config)
        new_trader.load_model()
        logger.info("模型加载成功，验证新交易员是否已训练。")
        assert new_trader.is_trained

        # 7. 性能分析
        logger.info("--- 开始性能分析 ---")
        trader.analyze_performance(signals_df)

    logger.info("TrendTrader 测试流程完成。")
