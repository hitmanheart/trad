import logging

from unittest.mock import MagicMock, patch

import gymnasium as gym
import numpy as np
import pandas as pd
import pytest

from gymnasium import spaces

# The class we are testing
from strategies.ai_traders.trader_trend import TrendTrader

# Configure logger
logger = logging.getLogger(__name__)


# --- Mock Implementations for Standalone Testing ---
class MockTradingEnv(gym.Env):
    """Mock of the TradingEnv for testing purposes."""

    def __init__(self, df, **kwargs):
        super().__init__()
        window_size = kwargs.get("window_size", 60)
        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf, shape=(1, window_size, df.shape[1]), dtype=np.float32
        )
        self.action_space = spaces.Discrete(3)
        self.df = df
        self.current_step = 0

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.current_step = 0
        return np.random.rand(1, self.observation_space.shape[1], self.observation_space.shape[2]).astype(
            np.float32
        ), {}

    def step(self, action):
        self.current_step += 1
        done = self.current_step >= len(self.df) - 1
        reward = np.random.rand()
        obs = np.random.rand(1, self.observation_space.shape[1], self.observation_space.shape[2]).astype(np.float32)
        return obs, reward, done, {}

    def __call__(self, *args, **kwargs):
        return self


# --- Test Configuration ---
TEST_CONFIG = {
    "trader_id": "trend_trader_test_001",
    "version": "1.0.0",
    "data": {
        "default_stock": "DUMMY_STOCK",
        "start_date": "2022-01-01",
        "end_date": "2023-06-30",
    },
    "environment": {"window_size": 60, "initial_balance": 100000},
    "models": {
        "default_model_type": "PPO",
        "PPO": {
            "policy": "MlpPolicy",
            "policy_kwargs": {
                "features_extractor_class": "ConvLSTMFeatureExtractor",
                "features_extractor_kwargs": {"features_dim": 128},
            },
        },
    },
    "model_save_dir": "models/test_traders",
}


def generate_dummy_data(days=500) -> pd.DataFrame:
    """Generates a dummy DataFrame for testing."""
    dates = pd.to_datetime(pd.date_range(start="2022-01-01", periods=days))
    price = 100 + np.cumsum(np.random.randn(days) * 0.5)
    return pd.DataFrame(
        {
            "date": dates,
            "open": price - np.abs(np.random.randn(days)),
            "high": price + np.abs(np.random.randn(days) * 2),
            "low": price - np.abs(np.random.randn(days) * 2),
            "close": price,
            "volume": np.random.randint(10000, 100000, size=days),
        }
    ).set_index("date")


@pytest.fixture
def patched_trader():
    """
    Fixture to initialize the trader with patched dependencies.
    This is a long-running fixture that handles all mocking.
    """
    dummy_data = generate_dummy_data()
    mock_data_loader_instance = MagicMock()
    mock_data_loader_instance.load_stock_data.return_value = dummy_data
    mock_data_loader_class = MagicMock()
    mock_data_loader_class.get_instance.return_value = mock_data_loader_instance

    # We patch all external dependencies here.
    # Note: The patch paths must correspond to where the objects are *looked up*,
    # which is within the 'trader_trend' module.
    with patch("strategies.ai_traders.trader_trend.BaseEnvTrader"), patch(
        "strategies.ai_traders.trader_trend.TradingEnv", MockTradingEnv
    ), patch("strategies.ai_traders.trader_trend.get_git_commit_hash", return_value="test_hash"), patch(
        "builtins.open", MagicMock()
    ), patch("json.dump", MagicMock()), patch("json.load", MagicMock(return_value=TEST_CONFIG)), patch(
        "strategies.ai_traders.trader_trend.DataLoader", mock_data_loader_class
    ), patch("talib.SMA", lambda *args, **kwargs: pd.Series(np.random.rand(len(dummy_data)))), patch(
        "talib.MACD", lambda *args, **kwargs: (pd.Series(0), pd.Series(0), pd.Series(0))
    ), patch("talib.RSI", lambda *args, **kwargs: pd.Series(np.random.rand(len(dummy_data)))):
        trader = TrendTrader(config=TEST_CONFIG)
        yield trader, dummy_data


def test_initialization(patched_trader):
    """Test that the trader initializes correctly."""
    trader, _ = patched_trader
    logger.info("1. Initializing Trader...")
    assert trader.trader_id == "trend_trader_test_001"
    assert not trader.is_trained
    assert trader.model is None


def test_data_preparation(patched_trader):
    """Test the data preparation step."""
    trader, _ = patched_trader
    logger.info("2. Preparing Data...")
    prepared_data = trader.prepare_data(stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01")
    assert not prepared_data.empty
    assert "ma5" in prepared_data.columns
    assert trader.data is not None


def test_model_training_and_prediction(patched_trader):
    """Test model training and subsequent prediction."""
    trader, dummy_data = patched_trader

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
    dummy_obs = trader.env.reset()
    action, _ = trader.predict(dummy_obs)
    assert action is not None


def test_model_save_and_load(patched_trader):
    """Test saving a trained model and loading it into a new instance."""
    trader, dummy_data = patched_trader
    trader.prepare_data(stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01")
    trader.train_model(data=trader.data, total_timesteps=64)

    # 5. Model Saving
    logger.info("5. Saving Model...")
    trader.save_model()
    # In a real test, you would check if the file was actually written.
    # Here we rely on the mock not crashing.

    # 6. Model Loading
    logger.info("6. Loading Model...")
    new_trader = TrendTrader(config=TEST_CONFIG)
    new_trader.load_model()
    assert new_trader.is_trained
    assert new_trader.model is not None
    logger.info("Model loaded successfully.")


def test_model_evaluation(patched_trader):
    """Test the model evaluation method."""
    trader, dummy_data = patched_trader
    trader.prepare_data(stock_code="DUMMY", start_date="2022-01-01", end_date="2023-01-01")
    trader.train_model(data=trader.data, total_timesteps=64)

    # 7. Model Evaluation
    logger.info("7. Evaluating Model...")
    test_env = MockTradingEnv(df=generate_dummy_data(100), window_size=60, initial_balance=10000)
    mean_reward, std_reward = trader.evaluate_model(test_env, n_eval_episodes=2)
    assert isinstance(mean_reward, float)
    assert isinstance(std_reward, float)
