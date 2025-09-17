"""
This module defines the TrendTrader, an AI-based trading agent that uses trend-following
strategies powered by reinforcement learning models (PPO or SAC).
"""

import logging
import os
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from stable_baselines3 import PPO, SAC
from stable_baselines3.common.base_class import BaseAlgorithm
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.evaluation import evaluate_policy
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor

# Local application imports, assuming they exist in the project structure.
# To make this file runnable standalone, mock implementations are provided in the __main__ block.
try:
    from core.governance.version_control import get_git_commit_hash
    from strategies.ai_traders.ai_base_trader import BaseEnvTrader
    from strategies.ai_traders.trader_stable import TradingEnv
    from trad_data.loader.data_loader import DataLoader
except ImportError:
    # Mock classes for standalone execution and testing
    TradingEnv = object
    BaseEnvTrader = object
    DataLoader = object

    def get_git_commit_hash():
        return "mock_git_hash"


# Configure logger
logger = logging.getLogger(__name__)


class ConvLSTMFeatureExtractor(BaseFeaturesExtractor):
    """
    A feature extractor for time-series data that combines a 1D Convolutional layer
    with an LSTM layer to capture both local patterns and temporal dependencies.

    Args:
        observation_space (gym.Space): The observation space of the environment.
        features_dim (int): The number of features to extract.
    """

    def __init__(self, observation_space, features_dim: int = 128):
        super().__init__(observation_space, features_dim)
        self.observation_space = observation_space  # 保存引用以便在forward中使用

        # 处理不同维度的observation_space
        if len(observation_space.shape) == 1:
            # 1维observation_space: (feature_dim,) - 直接使用全连接层
            feature_size = observation_space.shape[0]
            _window_size = 1  # 设置默认窗口大小
            # 对于1维输入，只需要全连接层
            self.fc = nn.Linear(feature_size, features_dim)
        elif len(observation_space.shape) == 2:
            # 2维observation_space: (window_size, feature_dim)
            _window_size, feature_size = observation_space.shape[0], observation_space.shape[1]
            # 设置Conv1d和LSTM层
            self.conv1 = nn.Conv1d(
                in_channels=feature_size, out_channels=32, kernel_size=3, padding=1
            )
            self.relu = nn.ReLU()
            self.lstm = nn.LSTM(input_size=32, hidden_size=64, num_layers=2, batch_first=True)
            self.fc = nn.Linear(64, features_dim)
        else:
            # 3维observation_space: (batch_size, window_size, feature_dim)
            _window_size, feature_size = observation_space.shape[1], observation_space.shape[2]
            # 设置Conv1d和LSTM层
            self.conv1 = nn.Conv1d(
                in_channels=feature_size, out_channels=32, kernel_size=3, padding=1
            )
            self.relu = nn.ReLU()
            self.lstm = nn.LSTM(input_size=32, hidden_size=64, num_layers=2, batch_first=True)
            self.fc = nn.Linear(64, features_dim)

    def forward(self, observations: torch.Tensor) -> torch.Tensor:
        """
        Forward pass of the feature extractor.

        Args:
            observations (torch.Tensor): The input observations from the environment.
                                         Shape: (batch_size, window_size, feature_dim) or (window_size, feature_dim)

        Returns:
            torch.Tensor: The extracted features. Shape: (batch_size, features_dim)
        """
        # 处理不同维度的输入
        if len(self.observation_space.shape) == 1:
            # 1维observation_space: 直接使用全连接层
            if observations.dim() == 1:
                observations = observations.unsqueeze(0)  # 添加batch维度
            return self.fc(observations)

        # 对于2维或3维observation_space，使用Conv1d + LSTM
        # 确保输入是3维的 (batch_size, window_size, feature_dim)
        if observations.dim() == 2:
            observations = observations.unsqueeze(0)  # 添加batch维度

        # Permute to (batch_size, feature_dim, window_size) for Conv1d
        x = observations.permute(0, 2, 1)
        x = self.relu(self.conv1(x))

        # Permute back to (batch_size, window_size, conv_out_channels) for LSTM
        x = x.permute(0, 2, 1)
        lstm_out, _ = self.lstm(x)

        # Take the output of the last time step
        last_step_out = lstm_out[:, -1, :]
        features = self.fc(last_step_out)
        return features


class TrendTrader(BaseEnvTrader):
    """
    An AI-based trend-following trader that uses PPO or SAC models from stable-baselines3.
    It operates within a custom trading environment and handles its own data preparation,
    training, signal generation, and model persistence.
    """

    SUPPORTED_MODELS: dict[str, type[BaseAlgorithm]] = {"PPO": PPO, "SAC": SAC}

    def __init__(self, config: dict[str, Any]):
        """
        Initializes the TrendTrader.

        Args:
            config (Dict[str, Any]): Configuration dictionary for the trader.
        """
        super().__init__(config)
        self.model: BaseAlgorithm | None = None
        self.is_trained: bool = False
        self.data: pd.DataFrame | None = None
        self.env: TradingEnv | None = None

    def prepare_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        Prepares training data by fetching stock data and calculating technical indicators.

        Args:
            stock_code (str): The stock code to fetch data for.
            start_date (str): The start date for the data range.
            end_date (str): The end date for the data range.

        Returns:
            pd.DataFrame: A DataFrame with historical data and calculated indicators.

        Raises:
            ValueError: If data cannot be fetched or if talib is not installed.
        """
        logger.info(f"Preparing data for {stock_code} from {start_date} to {end_date}")
        # This part should be adapted to use a proper data loader from the project
        # For this example, we assume a function `load_data` exists.
        try:
            df = DataLoader.get_instance().load_stock_data(
                symbol=stock_code, start_date=start_date, end_date=end_date
            )
        except Exception as e:
            logger.error(f"Could not load data for {stock_code}: {e}")
            raise ValueError(f"Failed to acquire data for {stock_code}") from e

        try:
            import talib as ta
        except ImportError:
            logger.error("TA-Lib is not installed. Please install it to use this trader.")
            raise

        df["ma5"] = ta.SMA(df["close"], timeperiod=5)
        df["ma10"] = ta.SMA(df["close"], timeperiod=10)
        df["ma20"] = ta.SMA(df["close"], timeperiod=20)
        df["ma60"] = ta.SMA(df["close"], timeperiod=60)
        df["macd"], df["macdsignal"], df["macdhist"] = ta.MACD(
            df["close"], fastperiod=12, slowperiod=26, signalperiod=9
        )
        df["rsi14"] = ta.RSI(df["close"], timeperiod=14)

        self.data = df.dropna()
        logger.info(f"Data preparation complete. {len(self.data)} records available.")
        return self.data

    def create_environment(self, data: pd.DataFrame, **kwargs) -> TradingEnv:
        """
        Creates the trading environment based on the prepared data.

        Args:
            data (pd.DataFrame): The data to be used by the environment.
            **kwargs: Additional arguments for the environment constructor.

        Returns:
            TradingEnv: An instance of the trading environment.
        """
        self.data = data
        env_config = self.config.get("environment", {})
        env_config.update(kwargs)

        # 获取基本面分析配置
        enable_fundamental = self.config.get(
            "enable_fundamental", False
        )  # TrendTrader默认不启用基本面
        fundamental_weight = self.config.get("fundamental_weight", 0.10)  # TrendTrader默认权重0.10

        # 添加基本面分析支持到环境参数
        if enable_fundamental and hasattr(self, "fundamental_analyzer"):
            env_config.update(
                {
                    "enable_fundamental": enable_fundamental,
                    "fundamental_analyzer": self.fundamental_analyzer,
                    "fundamental_weight": fundamental_weight,
                }
            )

        self.env = TradingEnv(df=self.data, **env_config)
        return self.env

    def train_model(self, data: pd.DataFrame, **kwargs) -> BaseAlgorithm | None:
        """
        Trains the reinforcement learning model.

        Args:
            data (pd.DataFrame): The training data.
            **kwargs: Additional arguments for the training process.

        Returns:
            Optional[BaseAlgorithm]: The trained model, or None if training fails.
        """
        self.data = data
        self.train(**kwargs)
        return self.model

    def train(self, **kwargs):
        """
        Internal method to handle the model training lifecycle.
        """
        model_type = self.config.get("models", {}).get("default_model_type", "PPO")
        model_config = self.config.get("models", {}).get(model_type, {})
        total_timesteps = kwargs.get("total_timesteps", 2048)

        self.env = self.create_environment(self.data)
        vec_env = make_vec_env(lambda: self.env, n_envs=1)

        policy_kwargs = model_config.get("policy_kwargs", {})
        if (
            "features_extractor_class" in policy_kwargs
            and policy_kwargs["features_extractor_class"] == "ConvLSTMFeatureExtractor"
        ):
            policy_kwargs["features_extractor_class"] = ConvLSTMFeatureExtractor

        model_class = self.SUPPORTED_MODELS.get(model_type)
        if not model_class:
            raise ValueError(f"Unsupported model type: {model_type}")

        self.model = model_class(
            policy=model_config.get("policy", "MlpPolicy"),
            env=vec_env,
            policy_kwargs=policy_kwargs,
            verbose=model_config.get("verbose", 0),
        )

        logger.info(f"Starting training for {model_type} model...")
        self.model.learn(total_timesteps=total_timesteps)
        self.is_trained = True
        logger.info("Model training complete.")

    def predict(
        self, obs: np.ndarray, deterministic: bool = True
    ) -> tuple[np.ndarray, np.ndarray | None]:
        """
        Makes a prediction using the trained model.

        Args:
            obs (np.ndarray): The observation from the environment.
            deterministic (bool): Whether to use deterministic actions.

        Returns:
            A tuple containing the action and the next state.

        Raises:
            RuntimeError: If the model is not trained yet.
        """
        if not self.is_trained or not self.model:
            raise RuntimeError("Model is not trained. Cannot make predictions.")
        return self.model.predict(obs, deterministic=deterministic)

    def generate_trading_signals(self, data: pd.DataFrame) -> dict:
        """
        生成交易信号。

        Args:
            data (pd.DataFrame): 最新的市场数据。

        Returns:
            dict: 包含交易信号的字典。
        """
        if not self.is_trained:
            try:
                self.load_model()
            except Exception as e:
                logger.info(f"未找到预训练模型，将开始新的训练: {e}")
                # 准备数据并训练
                prepared_data = self.prepare_data(data=data)
                self.train_model(prepared_data)

        if not self.model:
            logger.error("模型未能成功加载或训练，无法生成信号。")
            return {}

        # 创建环境并获取观察
        env = self.create_environment(data)
        obs = env.reset()

        # 使用模型预测
        actions, _ = self.predict(obs)
        signals = self._actions_to_signals(actions, data)
        return signals

    def _actions_to_signals(self, actions: np.ndarray, data: pd.DataFrame) -> dict:
        """
        将模型输出的动作转换为标准化的交易信号。
        """
        signals = {}

        # 获取股票代码列表
        if hasattr(data, "columns") and len(data.columns) > 0:
            stock_codes = data.columns.tolist()[:10]  # 限制前10只股票
        else:
            stock_codes = [
                f"stock_{i}"
                for i in range(min(10, len(actions) if hasattr(actions, "__len__") else 1))
            ]

        # 将动作转换为信号
        action_value = actions if np.isscalar(actions) else actions[0] if len(actions) > 0 else 0

        for i, stock_code in enumerate(stock_codes):
            target_position = 0.0
            if action_value == 1:  # Buy signal
                target_position = 1.0
            elif action_value == 2:  # Sell signal
                target_position = -1.0

            if target_position != 0.0:
                signals[stock_code] = {"target_position": target_position}

        return signals

    def _get_model_path(self) -> str:
        """Constructs the file path for saving or loading the model."""
        save_dir = self.config.get("model_save_dir", "models/traders")
        os.makedirs(save_dir, exist_ok=True)
        return os.path.join(save_dir, f"{self.trader_id}_{self.version}.zip")

    # 注意：save_model 方法已迁移到 BaseEnvTrader
    # 使用统一的持久化接口：self.save_model(model_id, metadata)

    # 注意：load_model 方法已迁移到 BaseEnvTrader
    # 使用统一的持久化接口：self.load_model(model_id, model_cls)

    def evaluate_model(
        self, test_env: TradingEnv, n_eval_episodes: int = 10
    ) -> tuple[float, float]:
        """
        Evaluates the model's performance on a test environment.

        Args:
            test_env (TradingEnv): The environment to evaluate on.
            n_eval_episodes (int): The number of episodes to run for evaluation.

        Returns:
            A tuple containing the mean reward and standard deviation of the reward.

        Raises:
            RuntimeError: If the model is not trained.
        """
        if not self.is_trained or not self.model:
            raise RuntimeError("Model is not trained. Cannot evaluate.")

        vec_test_env = make_vec_env(lambda: test_env, n_envs=1)
        mean_reward, std_reward = evaluate_policy(
            self.model, vec_test_env, n_eval_episodes=n_eval_episodes
        )
        logger.info(f"Evaluation result: Mean Reward = {mean_reward:.2f} +/- {std_reward:.2f}")
        return mean_reward, std_reward
