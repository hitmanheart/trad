import os

from typing import ClassVar, Dict, List, Optional, Union

import gymnasium as gym
import numpy as np
import pandas as pd
import talib as ta

from gymnasium import spaces
from sklearn.preprocessing import StandardScaler
from stable_baselines3 import PPO
from stable_baselines3.common.evaluation import evaluate_policy

from config.config_manager import get_config
from core.logging.log_config import get_logger
from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.risk.risk_manager import RiskManager
from trad_data.data_cache import DataCache

logger = get_logger(__name__)


class TradingEnv(gym.Env):
    """
    交易环境类，用于模拟股票交易并提供强化学习所需的状态、动作和奖励
    支持A股T+1交易规则
    """

    metadata: ClassVar[Dict[str, List[str]]] = {"render.modes": ["human"]}

    def __init__(
        self,
        data: pd.DataFrame,
        window_size: int,
        initial_balance: float,
        trader_id: str,
        risk_manager: Optional[RiskManager] = None,
    ):
        super().__init__()
        self.data = data
        self.window_size = window_size
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.shares_held = 0
        self.current_step = 0
        self.max_steps = len(data) - window_size - 1
        self.trader_id = trader_id
        self.purchase_dates = []
        self.risk_manager = risk_manager or RiskManager()
        self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
        self.performance_history = []
        self.action_space = spaces.Discrete(3)  # 0: Hold, 1: Buy, 2: Sell

        # Define feature names
        self.feature_names = [
            "open",
            "high",
            "low",
            "close",
            "volume",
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
        ]
        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf, shape=(len(self.feature_names),), dtype=np.float32
        )

        self.scaler = StandardScaler()
        self._fit_scaler(data)
        self.last_action = 0

    def _fit_scaler(self, data: pd.DataFrame):
        """拟合特征标准化器"""
        features = data[self.feature_names]
        self.scaler.fit(features)

    def _get_state(self):
        """获取当前状态"""
        start = self.current_step
        end = start + self.window_size
        window_data = self.data.iloc[start:end]

        # Use the last row of the window as the state
        state = window_data[self.feature_names].iloc[-1].values

        # Ensure state is a 1D array with the correct number of features
        if state.ndim > 1:
            state = state.flatten()

        # Pad if necessary (should not happen with correct windowing)
        if len(state) < len(self.feature_names):
            padding = np.zeros(len(self.feature_names) - len(state))
            state = np.concatenate([state, padding])

        # Standardize the state
        try:
            standardized_state = self.scaler.transform([state])
            return standardized_state[0]
        except Exception as e:
            logger.error(f"Error standardizing state: {e}")
            # Return a zero vector if scaling fails
            return np.zeros(len(self.feature_names))

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.balance = self.initial_balance
        self.shares_held = 0
        self.current_step = 0
        self.purchase_dates = []
        self.performance_history = []
        return self._get_state(), {}

    def step(self, action):
        self.current_step += 1
        current_price = self.data.iloc[self.current_step + self.window_size]["close"]
        current_date = self.data.index[self.current_step + self.window_size]
        reward = 0
        done = self.current_step >= self.max_steps

        # Apply action
        if action == 1:  # Buy
            # Risk control: max position size
            max_position_size = self.risk_params.get("max_position_size", 0.8)
            portfolio_value = self.balance + self.shares_held * current_price
            position_ratio = (self.shares_held * current_price) / portfolio_value if portfolio_value > 0 else 0

            # Sector boost logic (example)
            sector_boost = self.risk_manager.get_sector_boost("consumer")  # Example sector

            buy_ratio = (1 - position_ratio) * sector_boost
            shares_to_buy = (self.balance * buy_ratio) / current_price

            if position_ratio + buy_ratio <= max_position_size:
                self.balance -= shares_to_buy * current_price
                self.shares_held += shares_to_buy
                self.purchase_dates.append((current_date, shares_to_buy))
                logger.info(
                    f"买入: {shares_to_buy:.2f}股, 价格: {current_price:.2f}, 余额: {self.balance:.2f}, 日期: {current_date}, 板块加成: {sector_boost:.2f}"
                )
            else:
                logger.info("风险控制: 超过最大仓位限制，无法买入")
                reward -= 0.1  # Penalty for trying to exceed limits

        elif action == 2 and self.shares_held > 0:  # Sell
            earliest_purchase_date = min(d[0] for d in self.purchase_dates) if self.purchase_dates else None
            if earliest_purchase_date and (current_date - earliest_purchase_date).days >= 1:
                avg_purchase_price = (
                    sum(d[1] * self.data.loc[d[0]]["close"] for d in self.purchase_dates) / self.shares_held
                )

                # Stop-loss/take-profit
                if current_price < avg_purchase_price * (
                    1 - self.risk_params.get("stop_loss_threshold", 0.05)
                ) or current_price > avg_purchase_price * (1 + self.risk_params.get("take_profit_threshold", 0.1)):
                    self.balance += self.shares_held * current_price
                    logger.info(
                        f"卖出: {self.shares_held:.2f}股, 价格: {current_price:.2f}, 余额: {self.balance:.2f}, 日期: {current_date}"
                    )
                    self.shares_held = 0
                    self.purchase_dates = []
                else:
                    logger.info("风险控制: 未达到止损或止盈条件")
                    reward -= 0.1
            else:
                logger.info(f"T+1规则限制: 无法卖出，最早买入日期: {earliest_purchase_date}, 当前日期: {current_date}")
                reward -= 1

        # Update portfolio value and history
        portfolio_value = self.balance + self.shares_held * current_price
        self.performance_history.append(portfolio_value)

        # Calculate reward
        daily_return = (
            portfolio_value
            / (self.performance_history[-2] if len(self.performance_history) > 1 else self.initial_balance)
        ) - 1

        # Risk-adjusted reward (simplified Sharpe)
        volatility = np.std(self.performance_history) if len(self.performance_history) > 1 else 0
        sharpe_ratio = daily_return / (volatility + 1e-6)
        reward += sharpe_ratio

        # Update risk manager
        if self.current_step % 10 == 0:
            self.risk_manager.learn_from_performance(self.trader_id, reward)
            risk_report = self.risk_manager.check_drawdown(self.trader_id, pd.Series(self.performance_history))
            if risk_report.get("status") == "breached":
                logger.warning(f"风险控制: 超过最大回撤限制，当前回撤: {risk_report['drawdown']:.2%}")
                reward -= 10  # Heavy penalty for breaching max drawdown

        if done:
            self.balance += self.shares_held * current_price
            self.shares_held = 0
            logger.info(
                f"交易结束, 最终余额: {self.balance:.2f}, 收益率: {(self.balance / self.initial_balance - 1) * 100:.2f}%"
            )

        return self._get_state(), reward, done, False, {}

    def get_performance_metrics(self):
        """计算并返回关键性能指标。"""
        if not self.performance_history:
            return {
                "max_drawdown": 0.0,
                "profitability": 0.0,
                "sharpe_ratio": 0.0,
                "win_rate": 0.0,
            }

        returns = pd.Series(self.performance_history).pct_change().dropna()
        profitability = (self.performance_history[-1] / self.initial_balance) - 1
        sharpe_ratio = returns.mean() / (returns.std() + 1e-6) * np.sqrt(252) if returns.std() > 0 else 0

        cumulative = pd.Series(self.performance_history)
        peak = cumulative.cummax()
        drawdown = (cumulative - peak) / peak
        max_drawdown = drawdown.min()

        win_rate = (returns > 0).sum() / len(returns) if len(returns) > 0 else 0

        return {
            "profitability": profitability,
            "risk_adjusted_return": sharpe_ratio,
            "max_drawdown": max_drawdown,
            "win_rate": win_rate,
        }


class StableTrader(BaseEnvTrader):
    """
    保守型AI交易员，优先考虑风险控制和资本保值。
    - 利用多种模型（PPO, SAC）进行训练，选择表现最稳健的模型。
    - 结合新闻和政策分析，避免在高风险时期进行交易。
    - 采用保守的止损策略，严格控制回撤。
    """

    def __init__(self, config: Dict, news_loader: BaseNewsLoader, entity_extractor: EntityRelationExtractor):
        """
        初始化保守型交易员。
        """
        super().__init__(config)
        self.logger = get_logger(__name__)
        self.data_cache = DataCache()
        self.risk_manager = RiskManager()
        self.news_analyzer = NewsPolicyAnalyzer(news_loader=news_loader, entity_extractor=entity_extractor)

        app_config = get_config()
        self.cache_dir = app_config.get("cache", {}).get("dir", "cache")

        self.window_size = self.config.get("window_size", 30)
        self.total_timesteps = self.config.get("total_timesteps", 100000)
        self.improve_timesteps = self.config.get("improve_timesteps", 50000)
        self.risk_aversion = self.config.get("risk_aversion", 1.5)

        self.models = {}
        self.best_model = None
        self.env = None
        self.is_trained = False
        self.stock_limit = 10

    def prepare_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """准备训练数据，包括获取、计算指标和集成分析，并进行缓存。"""
        self.logger.info(f"为股票 {stock_code} 准备数据，时间范围: {start_date} 到 {end_date}")
        cache_key = f"stable_trader_data_{stock_code}_{start_date}_{end_date}"
        cached_df = self.data_cache.get(cache_key)
        if cached_df is not None:
            self.logger.info(f"成功从缓存加载股票 {stock_code} 的数据。")
            return cached_df

        self.logger.info(f"缓存未命中，开始从 DataLoader 获取股票 {stock_code} 的数据。")
        # Assuming a DataLoader class exists for this
        # df = self.data_loader.load_stock_data(stock_code, start_date, end_date)
        # Mocking data loading for now
        df = pd.DataFrame(np.random.rand(200, 5), columns=["open", "high", "low", "close", "volume"])
        df.index = pd.to_datetime(pd.date_range(start=start_date, periods=200))

        if df.empty:
            self.logger.error(f"无法获取股票 {stock_code} 的数据。")
            raise ValueError(f"无法获取股票数据: {stock_code}")

        df = self._calculate_technical_indicators(df)
        df = self._integrate_news_policy_analysis(df)

        self.data_cache.set(cache_key, df)
        self.logger.info(f"已将股票 {stock_code} 的处理后数据存入缓存。")
        return df

    def _calculate_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算技术指标。"""
        df_copy = df.copy()
        df_copy["ma5"] = ta.SMA(df_copy["close"], timeperiod=5)
        df_copy["ma10"] = ta.SMA(df_copy["close"], timeperiod=10)
        df_copy["ma20"] = ta.SMA(df_copy["close"], timeperiod=20)
        df_copy["ma60"] = ta.SMA(df_copy["close"], timeperiod=60)
        df_copy["macd"], df_copy["macdsignal"], df_copy["macdhist"] = ta.MACD(
            df_copy["close"], fastperiod=12, slowperiod=26, signalperiod=9
        )
        df_copy["rsi14"] = ta.RSI(df_copy["close"], timeperiod=14)
        df_copy["slowk"], df_copy["slowd"] = ta.STOCH(df_copy["high"], df_copy["low"], df_copy["close"])
        df_copy["fastj"] = 3 * df_copy["slowk"] - 2 * df_copy["slowd"]
        df_copy["upperband"], df_copy["middleband"], df_copy["lowerband"] = ta.BBANDS(
            df_copy["close"], timeperiod=20, nbdevup=2, nbdevdn=2, matype=0
        )
        df_copy["volume_ma5"] = ta.SMA(df_copy["volume"], timeperiod=5)
        df_copy["volume_ma10"] = ta.SMA(df_copy["volume"], timeperiod=10)
        return df_copy.dropna()

    def _integrate_news_policy_analysis(self, df: pd.DataFrame) -> pd.DataFrame:
        """集成新闻和政策分析。"""
        df_copy = df.copy()
        df_copy["news_impact"] = 0.0
        df_copy["policy_impact"] = 0.0
        for date in df_copy.index:
            try:
                news_impacts = self.news_analyzer.get_daily_news_impact(date.strftime("%Y-%m-%d"))
                if news_impacts:
                    avg_news_impact = sum(i["impact_score"] for i in news_impacts) / len(news_impacts)
                    df_copy.at[date, "news_impact"] = avg_news_impact

                policy_impact = self.news_analyzer.get_policy_impact(date.strftime("%Y-%m-%d"))
                df_copy.at[date, "policy_impact"] = policy_impact
            except Exception as e:
                self.logger.error(f"处理日期 {date} 的新闻政策分析时出错: {e}")
                continue
        return df_copy

    def create_environment(self, data: pd.DataFrame) -> TradingEnv:
        """根据提供的数据创建交易环境。"""
        self.env = TradingEnv(
            data=data,
            window_size=self.window_size,
            initial_balance=self.config.get("initial_balance", 1000000),
            trader_id=self.config.get("trader_id", "stable_trader_01"),
            risk_manager=self.risk_manager,
        )
        self.logger.info("交易环境创建成功。")
        return self.env

    def train_model(self, data: pd.DataFrame) -> Union[PPO, None]:
        """训练模型，并选择最佳模型。"""
        if self.env is None:
            self.create_environment(data)

        self.logger.info("开始训练 PPO 模型...")
        ppo_model = PPO("MlpPolicy", self.env, verbose=0)
        ppo_model.learn(total_timesteps=self.config.get("total_timesteps", 10000))
        self.models["ppo"] = ppo_model

        self.logger.info("开始训练第二个PPO模型作为备选...")
        ppo2_model = PPO("MlpPolicy", self.env, verbose=0)
        ppo2_model.learn(total_timesteps=self.config.get("total_timesteps", 10000))
        self.models["ppo2"] = ppo2_model

        self.logger.info("评估模型以选择最佳模型...")
        ppo_mean_reward, _ = evaluate_policy(self.models["ppo"], self.env, n_eval_episodes=5)
        ppo2_mean_reward, _ = evaluate_policy(self.models["ppo2"], self.env, n_eval_episodes=5)

        self.logger.info(f"PPO 模型平均奖励: {ppo_mean_reward:.2f}")
        self.logger.info(f"PPO2 模型平均奖励: {ppo2_mean_reward:.2f}")

        if ppo_mean_reward >= ppo2_mean_reward:
            self.best_model = self.models["ppo"]
            self.logger.info("选择 PPO 作为最佳模型。")
        else:
            self.best_model = self.models["ppo2"]
            self.logger.info("选择 PPO2 作为最佳模型。")

        self.is_trained = True
        return self.best_model

    def predict(self, observation: np.ndarray) -> np.ndarray:
        """使用训练好的模型进行决策。"""
        if not self.is_trained or self.best_model is None:
            self.logger.warning("模型尚未训练，无法进行决策。返回默认动作（持有）。")
            return np.array([0])

        action, _ = self.best_model.predict(observation, deterministic=True)

        # This part needs a proper way to get the current date for news analysis
        # For now, we assume it's handled outside or mocked
        # current_date = ...
        # news_impact_score = ...
        # policy_impact = ...

        # Example of adjustment logic
        # if news_impact_score > 0.5 and action[0] != 1:
        #     self.logger.info(f"强烈正面新闻影响 ({news_impact_score}), 调整决策为买入")
        #     action[0] = 1

        return action

    def save_model(self, file_path: str) -> None:
        """保存模型和相关参数到指定路径。"""
        if self.best_model is None:
            self.logger.error("没有可供保存的最佳模型。")
            raise ValueError("没有可供保存的最佳模型。")

        model_dir = os.path.dirname(file_path)
        os.makedirs(model_dir, exist_ok=True)

        # In SB3, save saves the model file. Config needs to be saved separately.
        self.best_model.save(file_path)

        # Example of saving config, though not directly supported by SB3 save
        # config_file = os.path.join(model_dir, "config.json")
        # with open(config_file, 'w') as f:
        #     json.dump(self.config, f)

        self.logger.info(f"模型已保存到 {file_path}")

    def load_model(self, file_path: str) -> None:
        """从指定路径加载模型和相关参数。"""
        if not os.path.exists(file_path):
            self.logger.error(f"模型文件不存在: {file_path}")
            raise FileNotFoundError(f"模型文件不存在: {file_path}")

        self.best_model = PPO.load(file_path)
        self.is_trained = True
        self.logger.info(f"模型已从 {file_path} 加载。")
