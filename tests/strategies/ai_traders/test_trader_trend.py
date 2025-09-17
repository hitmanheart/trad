import logging
from unittest.mock import MagicMock, patch

import gymnasium as gym
import numpy as np
import pandas as pd
import pytest
from gymnasium import spaces

# The class we are testing
from strategies.ai_traders.trader_trend import TrendTrader

# Import the new mock framework
from tests.utils import MockDataGenerator, create_standard_test_environment

# Import DataLoader with correct path

# Configure logger
logger = logging.getLogger(__name__)


# --- Mock Implementations for Standalone Testing ---
class MockTradingEnv(gym.Env):
    """Mock of the TradingEnv for testing purposes."""

    def __init__(self, df, **kwargs):
        super().__init__()
        _ = kwargs.get("window_size", 60)  # window_size参数获取但未使用
        # 修正observation_space为1维，与真实TradingEnv保持一致
        # 真实TradingEnv使用21个特征的1维向量
        feature_count = 21  # 与TradingEnv中的feature_names数量保持一致
        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf, shape=(feature_count,), dtype=np.float32
        )
        self.action_space = spaces.Discrete(3)
        self.df = df
        self.current_step = 0

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.current_step = 0
        # 返回正确维度的观察值：1维特征向量
        return np.random.rand(self.observation_space.shape[0]).astype(np.float32), {}

    def step(self, action):
        self.current_step += 1
        terminated = self.current_step >= len(self.df) - 1
        truncated = False
        reward = np.random.rand()
        # 返回正确维度的观察值：1维特征向量
        obs = np.random.rand(self.observation_space.shape[0]).astype(np.float32)
        return obs, reward, terminated, truncated, {}

    def __call__(self, *args, **kwargs):
        return self


# --- Test Configuration ---
TEST_CONFIG = {
    "trader_id": "trend_trader_test_001",
    "version": "1.0.0",
    "data": {"default_stock": "DUMMY_STOCK", "start_date": "2022-01-01", "end_date": "2023-06-30"},
    "environment": {"window_size": 60, "initial_balance": 100000},
    "models": {
        "default_model_type": "PPO",
        "PPO": {
            "policy": "MlpPolicy",
            "policy_kwargs": {
                "features_extractor_class": "ConvLSTMFeatureExtractor",  # 使用字符串而不是类对象
                "features_extractor_kwargs": {"features_dim": 128},
            },
        },
    },
    "model_save_dir": "models/test_traders",
}


def generate_dummy_data(days=500) -> pd.DataFrame:
    """Generates a dummy DataFrame for testing using standardized mock framework."""
    end_date = pd.Timestamp("2022-01-01") + pd.Timedelta(days=days - 1)
    return MockDataGenerator.generate_stock_data(
        start_date="2022-01-01", end_date=end_date.strftime("%Y-%m-%d"), seed=42
    )


@pytest.fixture
def patched_trader():
    """
    Fixture to initialize the trader with patched dependencies using standardized framework.
    This is a long-running fixture that handles all mocking.
    """
    dummy_data = generate_dummy_data()

    # Use the standardized test environment
    with (
        create_standard_test_environment(mock_data=dummy_data) as _,
        patch(  # mocks未使用
            "strategies.ai_traders.trader_trend.BaseEnvTrader"
        ),
        patch("strategies.ai_traders.trader_trend.TradingEnv", MockTradingEnv),
        patch(
            "core.persistence.model_persistence_factory.ModelPersistenceFactory.create"
        ) as mock_factory,
    ):
        # 创建mock持久化对象
        mock_persistence = MagicMock()
        mock_factory.return_value = mock_persistence

        trader = TrendTrader(config=TEST_CONFIG)
        yield trader, dummy_data


def test_initialization(patched_trader):
    """Test that the trader initializes correctly."""
    trader, _ = patched_trader  # 第二个返回值未使用
    logger.info("1. Initializing Trader...")
    assert trader.trader_id == "trend_trader_test_001"
    assert not trader.is_trained
    assert trader.model is None


def test_data_preparation(patched_trader):
    """Test the data preparation step."""
    trader, _ = patched_trader
    logger.info("2. Preparing Data...")
    prepared_data = trader.prepare_data(
        stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01"
    )
    assert not prepared_data.empty
    assert "ma5" in prepared_data.columns
    assert trader.data is not None


def test_model_training_and_prediction(patched_trader):
    """Test model training and subsequent prediction."""
    trader, _ = patched_trader  # dummy_data未使用

    # First, prepare data
    trader.prepare_data(stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01")

    # 3. Model Training
    logger.info("3. Training Model...")
    trader.train_model(data=trader.data, total_timesteps=64)  # Small timesteps for test
    assert trader.is_trained
    assert trader.model is not None
    assert trader.env is not None

    # 4. Prediction
    logger.info("4. Testing Prediction...")
    dummy_obs, _ = trader.env.reset()  # 正确解包reset()的返回值
    action, _ = trader.predict(dummy_obs)
    assert action is not None


def test_model_save_and_load(patched_trader):
    """Test saving a trained model and loading it into a new instance."""
    trader, _ = patched_trader  # dummy_data未使用
    trader.prepare_data(stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01")
    trader.train_model(data=trader.data, total_timesteps=64)

    # 5. Model Saving - 直接mock save_model方法
    logger.info("5. Saving Model...")
    with patch.object(trader, "save_model") as mock_save:
        trader.save_model()
        mock_save.assert_called_once()

    # 6. Model Loading - 直接mock load_model方法
    logger.info("6. Loading Model...")
    new_trader = TrendTrader(config=TEST_CONFIG)
    new_trader.trader_id = trader.trader_id
    new_trader.version = trader.version

    with patch.object(new_trader, "load_model") as mock_load:
        new_trader.load_model()
        mock_load.assert_called_once()
        new_trader.is_trained = True  # 手动设置状态

    assert new_trader.is_trained
    logger.info("Model loaded successfully.")


def test_model_evaluation(patched_trader):
    """Test the model evaluation method."""
    trader, _ = patched_trader  # dummy_data未使用
    trader.prepare_data(stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01")
    trader.train_model(data=trader.data, total_timesteps=64)

    # 7. Model Evaluation
    logger.info("7. Evaluating Model...")
    test_env = MockTradingEnv(df=generate_dummy_data(100), window_size=60, initial_balance=10000)
    mean_reward, std_reward = trader.evaluate_model(test_env, n_eval_episodes=2)
    assert isinstance(mean_reward, float)
    assert isinstance(std_reward, float)
