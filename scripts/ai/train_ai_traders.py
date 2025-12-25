"""AI Trader Training Module"""

from datetime import datetime, timedelta

import pandas as pd

from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_trend import TrendTrader
from zinfra.logging import get_logger

logger = get_logger(__name__)


def train_trend_trader(training_data: pd.DataFrame) -> bool:
    """Train the trend trader with provided data.

    Args:
        training_data: DataFrame with training data

    Returns:
        True if training was successful, False otherwise

    """
    try:
        trend_trader = TrendTrader()

        # Prepare the training data
        prepared_data = trend_trader.prepare_training_data(training_data)

        if prepared_data.empty:
            logger.error("No valid training data available for trend trader")
            return False

        # Configure the trend trader
        trend_config = {
            "models": {"default_model_type": "PPO", "PPO": {"policy": "MlpPolicy", "verbose": 1}},
            "env": {"lookback_window": 20, "initial_balance": 100000, "transaction_cost": 0.001},
        }

        # Update the trader configuration
        trend_trader.update_config(trend_config)

        # Train the model with more timesteps to speed up training
        trend_trader.train_model(prepared_data, total_timesteps=1000)

        # Save the model
        trend_trader.save_model("models/trend_trader")

        return True

    except Exception as e:
        logger.error(f"TrendTrader training failed: {e}")
        return False


def train_opportunistic_trader(training_data: pd.DataFrame) -> bool:
    """Train the opportunistic trader.

    Args:
        training_data: DataFrame with training data

    Returns:
        True if training was successful, False otherwise

    """
    try:
        opportunistic_trader = OpportunisticTrader()

        # Prepare training data
        prepared_data = opportunistic_trader.prepare_training_data(training_data)

        if prepared_data.empty:
            logger.error("No valid training data for opportunistic trader")
            return False

        # Configure the trader
        opp_config = {
            "strategy": {
                "indicators": ["rsi", "macd", "bollinger"],
                "risk_management": {"stop_loss": 0.05, "take_profit": 0.1, "position_size": 0.1},
                "train_params": {"ppo": {"learning_rate": 0.0003}},
            },
            "env": {"lookback_window": 30, "initial_balance": 100000, "transaction_cost": 0.001},
        }

        # Update configuration
        opportunistic_trader.update_config(opp_config)

        # Train the model
        opportunistic_trader.train_model(prepared_data, total_timesteps=2000)

        # Save the model
        opportunistic_trader.save_model("models/opportunistic_trader")

        return True

    except Exception as e:
        logger.error(f"OpportunisticTrader training failed: {e}")
        return False


def train_all_traders() -> bool:
    """Train all AI traders.

    Returns:
        True if all training was successful, False otherwise

    """
    try:
        # Load training data for all traders
        from trad_data.loader.data_loader import DataLoader

        data_loader = DataLoader()

        # Load candidate stocks
        candidates_df = data_loader.load_candidate_stocks()
        symbols = candidates_df["symbol"].tolist()[:10]  # Load first 10 stocks
        logger.info(f"Loaded {len(symbols)} stocks for training")

        # Set training period (last 3 months)
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")

        # Load training data
        training_data = data_loader.load_training_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
        )

        if training_data.empty:
            logger.error("No training data loaded, training aborted")
            return False

        # Train trend trader
        logger.info("Training TrendTrader...")
        trend_success = train_trend_trader(training_data)

        # Train opportunistic trader
        logger.info("Training OpportunisticTrader...")
        opp_success = train_opportunistic_trader(training_data)

        return trend_success and opp_success

    except Exception as e:
        logger.error(f"Failed to train all traders: {e}")
        return False


if __name__ == "__main__":
    success = train_all_traders()
    if success:
        print("All traders trained successfully!")
    else:
        print("Training failed for one or more traders.")
