from typing import Dict, Tuple
from datetime import datetime
import json
import os

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from stable_baselines3 import PPO, SAC
from stable_baselines3.common.evaluation import evaluate_policy

from data.data_loader import DataLoader
from utils.log_config import get_logger
from core.governance.version_control import get_git_commit_hash

# 统一日志
logger = get_logger(__name__)


class TrendTradingEnv:
    """
    Trading environment specifically designed for trend following strategies
    """

    def __init__(
        self,
        data: pd.DataFrame,
        risk_manager=None,
        trader_id=None,
        window_size: int = 60,
        initial_balance: float = 100000,
    ):
        self.data = data
        self.window_size = window_size
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.shares_held = 0
        self.current_step = 0
        self.max_steps = len(data) - window_size - 1
        self.action_space = [0, 1, 2]  # 0: Hold, 1: Buy, 2: Sell
        # State includes OHLCV and technical indicators
        self.observation_space = (window_size, 9)  # OHLCV + 4 technical indicators

        # 风险管理器相关
        self.risk_manager = risk_manager
        self.trader_id = trader_id
        # 获取初始风险参数
        self.risk_params = (
            self.risk_manager.get_trader_risk_params(self.trader_id) if self.risk_manager and self.trader_id else {}
        )
        # 环境阈值映射器
        self.env_threshold_mapper = (
            self.risk_manager.env_threshold_mapper
            if self.risk_manager and hasattr(self.risk_manager, "env_threshold_mapper")
            else None
        )
        # 性能历史记录
        self.performance_history = []
        # 无风险利率
        self.risk_free_rate = 0.02 / 252
        # 板块信息
        self.sector_info = {}  # 存储板块信息
        self.sector_boosts = {}  # 存储板块加成系数

        logger.info(f"趋势交易环境初始化完成，交易员ID: {self.trader_id}")

    def reset(self):
        self.balance = self.initial_balance
        self.shares_held = 0
        self.current_step = 0
        return self._get_state()

    def _calculate_indicators(self, data_window: pd.DataFrame) -> pd.DataFrame:
        """Calculate technical indicators for trend identification"""
        window = data_window.copy()

        # Moving Average
        window["sma_20"] = window["close"].rolling(window=20).mean()

        # Bollinger Bands
        window["bb_mid"] = window["close"].rolling(window=20).mean()
        window["bb_std"] = window["close"].rolling(window=20).std()
        window["bb_upper"] = window["bb_mid"] + 2 * window["bb_std"]
        window["bb_lower"] = window["bb_mid"] - 2 * window["bb_std"]

        # MACD
        window["ema12"] = window["close"].ewm(span=12, adjust=False).mean()
        window["ema26"] = window["close"].ewm(span=26, adjust=False).mean()
        window["macd"] = window["ema12"] - window["ema26"]

        # RSI
        delta = window["close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        window["rsi"] = 100 - (100 / (1 + rs))

        # Drop NaN values
        window = window.dropna()
        return window

    def _get_state(self):
        start = self.current_step
        end = self.current_step + self.window_size
        window = self.data.iloc[start:end].copy()

        # Calculate technical indicators
        window = self._calculate_indicators(window)

        # If window is empty after indicator calculation, return zeros
        if window.empty:
            return np.zeros((self.window_size, 9))

        # Select features: OHLCV + sma_20, bb_upper, bb_lower, macd, rsi
        features = window[["open", "high", "low", "close", "volume", "sma_20", "bb_upper", "bb_lower", "macd"]].values

        # Pad with zeros if necessary to maintain window size
        if len(features) < self.window_size:
            padding = np.zeros((self.window_size - len(features), 9))
            features = np.vstack((padding, features))

        return features

    def step(self, action):
        current_price = self.data.iloc[self.current_step + self.window_size]["close"]
        reward = 0
        done = False
        terminated = False

        # 定期更新风险参数和板块信息
        if self.risk_manager and self.current_step % 50 == 0:
            self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
            logger.info(f"更新交易员 {self.trader_id} 的风险参数: {self.risk_params}")

            # 获取板块加成系数
            if self.env_threshold_mapper:
                try:
                    # 假设我们有当前交易股票的板块信息
                    # 实际应用中，这里需要根据股票代码获取对应的板块
                    current_sector = "technology"  # 示例板块，实际应动态获取
                    self.sector_boosts = self.env_threshold_mapper.get_sector_boosts()
                    logger.info(f"更新板块加成系数: {self.sector_boosts}")
                except Exception as e:
                    logger.error(f"获取板块加成系数失败: {e}")

        # Execute action
        if action == 1 and self.balance > current_price:  # Buy
            # 检查仓位限制
            # 优先使用风险参数；若未提供，则从 risk_manager.config 读取统一的 max_position_size（安全回退 0.1）
            max_position_size = self.risk_params.get("max_position_size") if hasattr(self, "risk_params") else None
            if max_position_size is None:
                max_position_size = float(getattr(self.risk_manager, "config", {}).get("max_position_size", 0.1))

            # 应用板块加成（如果有）
            current_sector = "technology"  # 示例板块，实际应动态获取
            sector_boost = self.sector_boosts.get(current_sector, 1.0)  # 默认为1.0（无加成）
            base_position_size = max_position_size
            adjusted_position_size = min(base_position_size * sector_boost, 0.45)  # 限制最大仓位为45%

            proposed_position_value = self.balance * adjusted_position_size
            position_ratio = proposed_position_value / (self.balance + self.shares_held * current_price)

            if position_ratio <= adjusted_position_size:
                shares_to_buy = proposed_position_value / current_price
                self.shares_held += shares_to_buy
                self.balance -= shares_to_buy * current_price
                logger.info(
                    f"Buy: {shares_to_buy:.2f} shares at {current_price:.2f}, Balance: {self.balance:.2f}, 板块加成: {sector_boost:.2f}"
                )
            else:
                logger.warning(f"超过仓位限制，无法买入: {position_ratio:.2%} > {adjusted_position_size:.2%}")
                reward -= 10  # 惩罚违反风险限制的行为
        elif action == 2 and self.shares_held > 0:  # Sell
            # 检查止损止盈
            take_profit = self.risk_params.get("take_profit", 0.15)  # 默认15%
            stop_loss = self.risk_params.get("stop_loss", 0.08)  # 默认8%

            # 计算持仓成本
            avg_cost = (self.initial_balance - self.balance) / self.shares_held if self.shares_held > 0 else 0
            price_change = (current_price - avg_cost) / avg_cost if avg_cost > 0 else 0

            # 计算是否应该卖出（达到止盈或止损）
            should_sell = False
            if price_change >= take_profit:
                should_sell = True
                logger.info(f"达到止盈: {price_change:.2%} >= {take_profit:.2%}")
                reward += 20  # 止盈奖励
            elif price_change <= -stop_loss:
                should_sell = True
                logger.info(f"达到止损: {price_change:.2%} <= {-stop_loss:.2%}")
                reward -= 20  # 止损惩罚

            if should_sell or action == 2:
                self.balance += self.shares_held * current_price
                logger.info(f"Sell: {self.shares_held:.2f} shares at {current_price:.2f}, Balance: {self.balance:.2f}")
                self.shares_held = 0

        # Calculate reward based on trend following performance
        portfolio_value = self.balance + self.shares_held * current_price
        # Use risk-adjusted return as reward
        prev_portfolio_value = (
            self.initial_balance
            if self.current_step == 0
            else (
                self.balance
                - self.shares_held * current_price
                + self.shares_held * self.data.iloc[self.current_step + self.window_size - 1]["close"]
            )
        )

        # Calculate Sharpe ratio approximation as reward
        daily_return = (portfolio_value / prev_portfolio_value) - 1
        excess_return = daily_return - self.risk_free_rate

        # 计算最大回撤
        drawdown = (prev_portfolio_value - portfolio_value) / prev_portfolio_value
        max_drawdown = self.risk_params.get("max_drawdown", 0.12)  # 默认12%
        if drawdown > max_drawdown:
            logger.warning(f"超过最大回撤限制，当前回撤: {drawdown:.2%} > {max_drawdown:.2%}")
            terminated = True  # 终止交易
            reward -= 100  # 严厉惩罚

        # Simple reward based on excess return and trend alignment
        reward += excess_return * 1000  # Amplify reward

        # 定期记录和反馈性能
        if self.risk_manager and self.current_step % 10 == 0:
            # 计算市场波动性 (使用过去20天的收益率标准差)
            if self.current_step + self.window_size - 20 >= 0:
                returns = self.data.iloc[
                    self.current_step + self.window_size - 20 : self.current_step + self.window_size
                ]["close"].pct_change()
                market_volatility = returns.std() * np.sqrt(252) if len(returns) > 1 else 0
                self.risk_manager.update_market_volatility(market_volatility)

            # 记录性能
            performance = {
                "date": (
                    self.data.iloc[self.current_step + self.window_size]["date"]
                    if "date" in self.data.columns
                    else str(pd.Timestamp.now())
                ),
                "portfolio_value": portfolio_value,
                "daily_return": daily_return,
                "max_drawdown": drawdown,
                "sharpe_ratio": (
                    excess_return / (self.data["close"].pct_change().std() * np.sqrt(252) + 1e-8)
                    if self.data["close"].pct_change().std() > 0
                    else 0
                ),
                "trades": self.current_step // 10,  # 近似交易次数
            }
            self.performance_history.append(performance)

            # 反馈性能给风险管理器
            self.risk_manager.update_trader_performance(self.trader_id, performance)

            # 每50步进行一次学习
            if self.current_step % 50 == 0:
                self.risk_manager.learn_from_performance(self.trader_id)

        # Check if done
        self.current_step += 1
        if self.current_step >= self.max_steps or terminated:
            done = True
            # Sell all shares at the end
            self.balance += self.shares_held * current_price
            self.shares_held = 0
            logger.info(
                f"Trading ended, Final balance: {self.balance:.2f}, Return: {(self.balance / self.initial_balance - 1) * 100:.2f}%"
            )

        return self._get_state(), reward, done, {"portfolio_value": portfolio_value}


class ConvLSTMPPO(PPO):
    """
    PPO model with Convolutional LSTM for trend pattern recognition
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Replace the features extractor with ConvLSTM
        self.policy.features_extractor = ConvLSTMFeatureExtractor(
            self.policy.observation_space, self.policy.action_space
        )


class ConvLSTMFeatureExtractor(nn.Module):
    """Convolutional LSTM feature extractor for time series data"""

    def __init__(self, observation_space, action_space):
        super().__init__()
        self.window_size = observation_space.shape[0]
        self.feature_dim = observation_space.shape[1]

        # ConvLSTM layers
        self.conv1 = nn.Conv1d(in_channels=self.feature_dim, out_channels=32, kernel_size=3, padding=1)
        self.lstm = nn.LSTM(input_size=32, hidden_size=64, num_layers=2, batch_first=True)
        self.fc = nn.Linear(64, 128)

        # Calculate features dimension
        self.features_dim = 128

    def forward(self, observations):
        # observations shape: (batch_size, window_size, feature_dim)
        x = observations.permute(0, 2, 1)  # (batch_size, feature_dim, window_size)

        # Convolutional layer
        x = torch.relu(self.conv1(x))
        x = x.permute(0, 2, 1)  # (batch_size, window_size, 32)

        # LSTM layer
        _, (hidden, _) = self.lstm(x)
        x = hidden[-1]  # Take the last hidden state

        # Fully connected layer
        x = torch.relu(self.fc(x))
        return x


class TrendTrader:
    """
    Trend following trader based on SAC and ConvLSTM-enhanced PPO
    """

    def __init__(self, config: Dict):
        self.config = config
        self.models = {"conv_lstm_ppo": None, "sac": None}
        self.best_model = None
        self.env = None
        self.is_trained = False

    def prepare_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """Prepare training data with trend-related features"""
        logger.info(f"Fetching stock data: {stock_code}, Start: {start_date}, End: {end_date}")

        # Use DataLoader to get stock data
        data_loader = DataLoader()
        df = data_loader.get_stock_data(stock_code, start_date, end_date)

        if df.empty:
            raise ValueError(f"Failed to fetch data for {stock_code}")

        logger.info(f"Successfully loaded {len(df)} rows of data for {stock_code}")
        return df

    def create_environment(self, data: pd.DataFrame) -> TrendTradingEnv:
        """Create trend trading environment"""
        self.env = TrendTradingEnv(
            data,
            window_size=self.config.get("window_size", 60),
            initial_balance=self.config.get("initial_balance", 100000),
        )
        return self.env

    def train_models(self, data: pd.DataFrame) -> Tuple[ConvLSTMPPO, SAC]:
        """Train ConvLSTM-PPO and SAC models"""
        if self.env is None:
            self.create_environment(data)

        # Train ConvLSTM-PPO model
        logger.info("Starting ConvLSTM-PPO model training...")
        self.models["conv_lstm_ppo"] = ConvLSTMPPO(
            "MlpPolicy",
            self.env,
            verbose=1,
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            gamma=0.99,
            ent_coef=0.01,
            clip_range=0.2,
        )
        self.models["conv_lstm_ppo"].learn(total_timesteps=self.config.get("total_timesteps", 100000))

        # Train SAC model
        logger.info("Starting SAC model training...")
        self.models["sac"] = SAC(
            "MlpPolicy",
            self.env,
            verbose=1,
            learning_rate=3e-4,
            buffer_size=100000,
            batch_size=64,
            gamma=0.99,
            tau=0.005,
        )
        self.models["sac"].learn(total_timesteps=self.config.get("total_timesteps", 100000))

        self.is_trained = True
        # Select the best performing model
        self.select_best_model()
        return self.models["conv_lstm_ppo"], self.models["sac"]

    def select_best_model(self) -> None:
        """Evaluate and select the best model"""
        if not self.is_trained:
            logger.warning("Models not trained yet, cannot select best model")
            return

        # Evaluate ConvLSTM-PPO
        ppo_mean_reward, _ = evaluate_policy(self.models["conv_lstm_ppo"], self.env, n_eval_episodes=5)
        # Evaluate SAC
        sac_mean_reward, _ = evaluate_policy(self.models["sac"], self.env, n_eval_episodes=5)

        logger.info(f"ConvLSTM-PPO mean reward: {ppo_mean_reward:.2f}")
        logger.info(f"SAC mean reward: {sac_mean_reward:.2f}")

        if ppo_mean_reward > sac_mean_reward:
            self.best_model = self.models["conv_lstm_ppo"]
            logger.info("Selected ConvLSTM-PPO as best model")
        else:
            self.best_model = self.models["sac"]
            logger.info("Selected SAC as best model")

    def make_decision(self, state: np.ndarray) -> int:
        """Make trading decision based on current state"""
        if self.best_model is None:
            logger.warning("No model available, returning default action: Hold")
            return 0

        action, _ = self.best_model.predict(state, deterministic=True)
        return int(action)

    def self_improve(self, new_data: pd.DataFrame) -> None:
        """Self-improve using new market data"""
        logger.info("Starting self-improvement process...")
        # Create new environment with new data
        new_env = TrendTradingEnv(
            new_data,
            window_size=self.config.get("window_size", 60),
            initial_balance=self.config.get("initial_balance", 100000),
        )
        # Continue training the best model
        if self.best_model is not None:
            self.best_model.set_env(new_env)
            self.best_model.learn(total_timesteps=self.config.get("improve_timesteps", 50000))
            logger.info("Self-improvement completed")
        else:
            logger.warning("No model available for self-improvement")

    def save_model(self, path: str) -> None:
        """Save the best model"""
        if self.best_model is not None:
            model_path = f"{path}.zip"
            self.best_model.save(model_path)
            logger.info(f"Model saved to: {model_path}")

            # 保存元数据
            metadata = {
                "saved_at": datetime.now().isoformat(),
                "git_commit_hash": get_git_commit_hash(),
                "model_class": self.best_model.__class__.__name__,
                "config": self.config,
            }
            meta_path = f"{path}_meta.json"
            with open(meta_path, "w") as f:
                json.dump(metadata, f, indent=4)
            logger.info(f"Model metadata saved to: {meta_path}")
        else:
            logger.warning("No model available to save")

    def load_model(self, path: str) -> None:
        """Load a saved model"""
        model_path = f"{path}.zip"
        meta_path = f"{path}_meta.json"

        if not os.path.exists(model_path):
            logger.error(f"Model file not found at: {model_path}")
            return

        model_class_name = "ConvLSTMPPO"  # Default
        if os.path.exists(meta_path):
            with open(meta_path, "r") as f:
                metadata = json.load(f)
            logger.info(f"Loaded model metadata from: {meta_path}")

            # Version check
            saved_commit_hash = metadata.get("git_commit_hash")
            current_commit_hash = get_git_commit_hash()
            if saved_commit_hash and saved_commit_hash != current_commit_hash:
                logger.warning(
                    f"Git commit hash mismatch! Model was saved with {saved_commit_hash}, but current is {current_commit_hash}."
                )

            model_class_name = metadata.get("model_class", "ConvLSTMPPO")
        else:
            logger.warning(f"Metadata file not found at: {meta_path}. Assuming ConvLSTMPPO model.")

        try:
            if model_class_name == "SAC":
                self.models["sac"] = SAC.load(model_path)
                self.best_model = self.models["sac"]
                logger.info(f"Loaded SAC model from: {model_path}")
            else:  # Default to ConvLSTMPPO
                self.models["conv_lstm_ppo"] = ConvLSTMPPO.load(model_path)
                self.best_model = self.models["conv_lstm_ppo"]
                logger.info(f"Loaded ConvLSTMPPO model from: {model_path}")

            self.is_trained = True
        except Exception as e:
            logger.error(f"Error loading model from {model_path}: {e}")


if __name__ == "__main__":
    # Test code
    config = {"window_size": 60, "total_timesteps": 100000, "improve_timesteps": 50000, "initial_balance": 100000}

    # Create trader instance
    trader = TrendTrader(config)

    # Prepare data (using Ping An Bank as example)
    data = trader.prepare_data("000001", "2018-01-01", "2023-12-31")
    print(f"Data shape: {data.shape}")
    print(data.head())

    # Train models
    ppo_model, sac_model = trader.train_models(data)

    # Evaluate model
    mean_reward, std_reward = evaluate_policy(trader.best_model, trader.env, n_eval_episodes=10)
    print(f"Mean reward: {mean_reward:.2f} +/- {std_reward:.2f}")

    # Save model
    trader.save_model("trend_trader_best_model")

    # Self-improve with new data (2024 data)
    new_data = trader.prepare_data("000001", "2024-01-01", "2024-06-30")
    trader.self_improve(new_data)

    # Evaluate again after improvement
    mean_reward_after, std_reward_after = evaluate_policy(
        trader.best_model, TrendTradingEnv(new_data), n_eval_episodes=5
    )
    print(f"Mean reward after improvement: {mean_reward_after:.2f} +/- {std_reward_after:.2f}")
