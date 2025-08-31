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

from core.logging.log_config import get_logger
from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from strategies.ai_traders.base_trader import BaseEnvTrader
from strategies.risk.risk_manager import RiskManager
from trad_data.data_cache import DataCache
from trad_data.loader.data_loader import DataLoader

# 统一日志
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
        window_size: int = 30,
        initial_balance: float = 100000,
        risk_manager: Optional[RiskManager] = None,
        trader_id: str = "stable",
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
        # 记录买入时间，用于T+1规则
        self.purchase_dates = []
        # 初始化风险管理器
        self.risk_manager = risk_manager or RiskManager()
        # 获取初始风险参数
        self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
        # 性能历史记录
        self.performance_history = []

        # 定义动作空间: 0-持有, 1-买入, 2-卖出
        self.action_space = spaces.Discrete(3)

        # 定义观察空间: OHLCV数据窗口 + 技术指标
        # 计算特征数量 (5个原始特征 + 技术指标数量)
        feature_count = 21  # 5个OHLCV特征 + 16个技术指标
        self.observation_space = spaces.Box(low=0, high=np.inf, shape=(window_size, feature_count), dtype=np.float32)
        # 初始化特征标准化器
        self.scaler = StandardScaler()
        # 拟合标准化器
        self._fit_scaler(data)
        # 初始化上一个动作
        self.last_action = 0

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.balance = self.initial_balance
        self.shares_held = 0
        self.current_step = 0
        return self._get_state(), {}

    def _fit_scaler(self, data: pd.DataFrame):
        """拟合特征标准化器"""
        # 选择用于训练的特征
        features = [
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
        # 拟合标准化器
        self.scaler.fit(data[features].values)

    def _get_state(self):
        start = self.current_step
        end = self.current_step + self.window_size
        # 选择特征
        features = [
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
        # 获取原始状态
        state = self.data.iloc[start:end][features].values
        # 标准化状态
        state_scaled = self.scaler.transform(state)
        return state_scaled

    def step(self, action):
        current_price = self.data.iloc[self.current_step + self.window_size]["close"]
        reward = 0
        terminated = False
        truncated = False

        # 获取当前日期
        current_date = self.data.index[self.current_step + self.window_size]

        # 执行动作
        if action == 1 and self.balance > current_price:  # 买入
            # 计算当前投资组合价值
            portfolio_value = self.balance + self.shares_held * current_price
            # 检查仓位限制
            # 优先使用风险参数；若未提供，则从 risk_manager.config 读取统一的 max_position_size（安全回退 0.1）
            max_position_size = self.risk_params.get("max_position_size") if hasattr(self, "risk_params") else None
            if max_position_size is None:
                max_position_size = float(getattr(self.risk_manager, "config", {}).get("max_position_size", 0.1))
            base_position_size = 0.1  # 基础买入比例

            # 获取板块加成系数
            sector_boost = 1.0
            if hasattr(self.risk_manager, "env_threshold_mapper") and self.risk_manager.env_threshold_mapper:
                sector_boosts = self.risk_manager.env_threshold_mapper.get_sector_boosts()
                # 假设我们知道当前股票所属板块
                # 在实际应用中，这里应该根据当前交易的股票获取其所属板块
                # 为简化示例，我们使用'consumer'作为示例板块
                sector = "consumer"
                sector_boost = sector_boosts.get(sector, 1.0)

            # 应用板块加成后的买入比例
            adjusted_position_size = min(base_position_size * sector_boost, max_position_size)
            proposed_position_value = self.balance * adjusted_position_size
            position_ratio = proposed_position_value / portfolio_value

            if position_ratio <= max_position_size:
                shares_to_buy = self.balance * adjusted_position_size / current_price  # 用调整后的比例买入
                self.shares_held += shares_to_buy
                self.balance -= shares_to_buy * current_price
                # 记录买入日期
                self.purchase_dates.append((current_date, shares_to_buy))
                logger.info(
                    f"买入: {shares_to_buy:.2f}股, 价格: {current_price:.2f}, 余额: {self.balance:.2f}, 日期: {current_date}, 板块加成: {sector_boost:.2f}"
                )
            else:
                logger.info("风险控制: 超过最大仓位限制，无法买入")
                reward -= 2  # 给予惩罚
        elif action == 2 and self.shares_held > 0:  # 卖出
            # 检查T+1规则
            if len(self.purchase_dates) > 0:
                earliest_purchase_date = self.purchase_dates[0][0]
                # 检查是否至少间隔一天
                if (current_date - earliest_purchase_date).days >= 1:
                    # 计算买入均价
                    avg_purchase_price = sum(
                        date_share[1] * self.data.loc[date_share[0]]["close"] for date_share in self.purchase_dates
                    ) / sum(date_share[1] for date_share in self.purchase_dates)
                    # 检查止损止盈
                    # 注意参数顺序: entry_price, current_price, symbol
                    if self.risk_manager.check_stop_loss_take_profit(avg_purchase_price, current_price, "STOCK"):
                        self.balance += self.shares_held * current_price
                        logger.info(
                            f"卖出: {self.shares_held:.2f}股, 价格: {current_price:.2f}, 余额: {self.balance:.2f}, 日期: {current_date}"
                        )
                        self.shares_held = 0
                        self.purchase_dates = []
                    else:
                        logger.info("风险控制: 未达到止损或止盈条件")
                        reward -= 1
                else:
                    logger.info(
                        f"T+1规则限制: 无法卖出，最早买入日期: {earliest_purchase_date}, 当前日期: {current_date}"
                    )
                    # 视为无效动作，给予惩罚
                    reward -= 1
            else:
                logger.info("没有可卖出的股票")

        # 计算投资组合价值
        portfolio_value = self.balance + self.shares_held * current_price
        prev_portfolio_value = (
            self.initial_balance
            if self.current_step == 0
            else self.balance
            - self.shares_held * current_price
            + self.shares_held * self.data.iloc[self.current_step + self.window_size - 1]["close"]
        )

        # 定期更新风险参数
        if self.current_step % 50 == 0:
            self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
            logger.info(f"更新交易员 {self.trader_id} 的风险参数: {self.risk_params}")

        # 检查最大回撤
        risk_report = self.risk_manager.get_risk_report()
        if "drawdown" in risk_report and risk_report["drawdown"] > self.risk_params["max_drawdown"]:
            logger.warning(f"风险控制: 超过最大回撤限制，当前回撤: {risk_report['drawdown']:.2%}")
            terminated = True  # 终止交易
            reward -= 10  # 严厉惩罚
        elif "status" in risk_report and risk_report["status"] == "no_data":
            logger.info("风险报告: 暂无足够数据计算回撤")

        # 计算风险调整后的奖励
        daily_return = (portfolio_value - prev_portfolio_value) / (prev_portfolio_value + 1e-8)
        # 计算波动率 (简化版，使用最近5天的收益率标准差)
        if self.current_step >= 5:
            recent_returns = []
            for i in range(5):
                step = self.current_step - i
                if step >= 0:
                    prev_pv = (
                        self.initial_balance
                        if step == 0
                        else self.balance
                        - self.shares_held * current_price
                        + self.shares_held * self.data.iloc[step + self.window_size - 1]["close"]
                    )
                    curr_pv = self.balance + self.shares_held * self.data.iloc[step + self.window_size]["close"]
                    recent_returns.append((curr_pv - prev_pv) / (prev_pv + 1e-8))
            volatility = np.std(recent_returns) if recent_returns else 0
        else:
            volatility = 0

        # 更新市场波动性
        self.risk_manager.update_market_volatility(volatility)

        # 风险调整后回报 (夏普比率的简化版)
        risk_free_rate = 0.02 / 252  # 日无风险利率
        sharpe_ratio = (daily_return - risk_free_rate) / (volatility + 1e-8) * np.sqrt(252)  # 年化夏普比率

        # 记录交易表现
        performance = {
            "date": current_date,
            "portfolio_value": portfolio_value,
            "daily_return": daily_return,
            "volatility": volatility,
            "sharpe_ratio": sharpe_ratio,
            "max_drawdown": risk_report.get("drawdown", 0),
        }
        # 初始化performance_history属性（如果不存在）
        if not hasattr(self, "performance_history"):
            self.performance_history = []
        self.performance_history.append(portfolio_value)

        # 定期向风险管理器更新交易表现
        if self.current_step % 10 == 0:
            # 假设trader_id是1（实际应用中应设置为唯一标识）
            self.risk_manager.update_trader_performance(1, performance)
            # 根据表现更新RL模型
            self.risk_manager.learn_from_performance(reward)

        # 交易成本惩罚
        transaction_cost = 0
        if action != 0:
            # 假设交易成本为交易额的0.015%（万分之1.5）
            transaction_cost = 0.00015 * abs(self.shares_held * current_price)
            # 转换为收益率惩罚
            transaction_cost_penalty = transaction_cost / portfolio_value
        else:
            transaction_cost_penalty = 0

        # 策略一致性奖励
        consistency_reward = 0
        if hasattr(self, "last_action") and action == self.last_action:
            consistency_reward = 0.05  # 保持相同动作的小奖励
        self.last_action = action

        # 计算超额收益率
        excess_return = daily_return - risk_free_rate

        # 最终奖励计算
        risk_adjusted_return = excess_return
        reward = (risk_adjusted_return - transaction_cost_penalty + consistency_reward) * 100  # 放大奖励

        # 检查是否结束
        self.current_step += 1
        if self.current_step >= self.max_steps:
            terminated = True
            # 最终卖出所有股票
            self.balance += self.shares_held * current_price
            self.shares_held = 0
            logger.info(
                f"交易结束, 最终余额: {self.balance:.2f}, 收益率: {(self.balance / self.initial_balance - 1) * 100:.2f}%"
            )

        return self._get_state(), reward, terminated, truncated, {"portfolio_value": portfolio_value}

    def get_performance_metrics(self):
        """
        计算并返回关键性能指标。
        """
        # 使用 self.performance_history 计算指标
        if not self.performance_history:
            return {
                "profitability": 0.0,
                "risk_adjusted_return": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,  # 占位符
            }

        portfolio_values = pd.Series(self.performance_history)

        # 1. 盈利能力 (总回报率)
        profitability = (portfolio_values.iloc[-1] / self.initial_balance) - 1

        # 2. 风险调整后回报 (夏普比率)
        returns = portfolio_values.pct_change().dropna()
        sharpe_ratio = returns.mean() / returns.std() * np.sqrt(252) if returns.std() > 0 else 0.0

        # 3. 最大回撤
        cumulative_max = portfolio_values.cummax()
        drawdown = (portfolio_values - cumulative_max) / cumulative_max
        max_drawdown = drawdown.min() if not drawdown.empty else 0.0

        # 4. 胜率 (需要更精细的交易记录, 此处为占位符)
        # 胜率计算需要记录每一笔完整交易（买入和卖出）的盈亏。
        # 当前环境的设计侧重于状态和奖励，没有直接记录交易历史。
        # 这是一个简化实现，未来可以扩展。
        win_rate = 0.5  # 暂时使用占位符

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

    def __init__(self, config: Dict):
        """
        初始化保守型交易员。

        Args:
            config (Dict): 交易员的配置字典，包含以下键：
                - window_size (int): 用于特征工程的时间窗口大小。
                - total_timesteps (int): 初始训练的总时间步数。
                - improve_timesteps (int): 自我提升阶段的训练总时间步数。
                - risk_aversion (float): 风险规避系数，用于调整交易决策。
        """
        super().__init__(config)
        self.logger = get_logger(__name__)
        self.data_loader = DataLoader()
        self.risk_manager = RiskManager()
        self.news_analyzer = NewsPolicyAnalyzer()
        # 使用统一配置的缓存目录
        from config.config_manager import get_config

        unified_config = get_config()
        cache_config = unified_config.get("cache", {})
        cache_dir = cache_config.get("cache_dir", "./cache/conservative_trader")
        self.cache = DataCache(cache_dir=cache_dir)

        # 从配置中获取参数
        self.window_size = self.config.get("window_size", 30)
        self.total_timesteps = self.config.get("total_timesteps", 100000)
        self.improve_timesteps = self.config.get("improve_timesteps", 50000)
        self.risk_aversion = self.config.get("risk_aversion", 1.5)  # 较高的风险规避

        # 模型和环境
        self.models = {}
        self.best_model = None
        self.env = None
        self.is_trained = False
        # 初始化数据缓存（统一配置）
        from config.config_manager import get_config

        unified_config = get_config()
        self.data_cache = DataCache.get_instance(config=unified_config)
        # 设置单个交易员关注的股票数量
        self.stock_limit = 10

    def prepare_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        准备训练数据，包括获取、计算指标和集成分析，并进行缓存。

        Args:
            stock_code (str): 股票代码。
            start_date (str): 开始日期。
            end_date (str): 结束日期。

        Returns:
            pd.DataFrame: 处理后的数据。
        """
        self.logger.info(f"为股票 {stock_code} 准备数据，时间范围: {start_date} 到 {end_date}")

        # 统一调整参数
        adjust = "qfq"
        cache_key = f"stock_{stock_code}_{start_date}_{end_date}_{adjust}"

        # 尝试从缓存获取数据
        cached_df = self.data_cache.get(cache_key)
        if cached_df is not None:
            self.logger.info(f"成功从缓存加载股票 {stock_code} 的数据。")
            return cached_df

        # 缓存未命中，从数据加载器获取
        self.logger.info(f"缓存未命中，开始从 DataLoader 获取股票 {stock_code} 的数据。")
        df = self.data_loader.get_stock_data(stock_code, start_date, end_date, adjust)

        if df.empty:
            self.logger.error(f"无法获取股票 {stock_code} 的数据。")
            raise ValueError(f"无法获取股票数据: {stock_code}")

        # 计算技术指标
        df = self._calculate_technical_indicators(df)
        self.logger.info(f"为 {stock_code} 计算技术指标完成。")

        # 集成新闻和政策分析
        df = self._integrate_news_policy_analysis(df)
        self.logger.info(f"为 {stock_code} 集成新闻和政策分析完成。")

        # 存入缓存
        self.data_cache.set(cache_key, df)
        self.logger.info(f"已将股票 {stock_code} 的处理后数据存入缓存。")

        return df

    def _calculate_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        计算技术指标。
        """
        df_copy = df.copy()
        df_copy["ma5"] = ta.SMA(df_copy["close"], timeperiod=5)
        df_copy["ma10"] = ta.SMA(df_copy["close"], timeperiod=10)
        df_copy["ma20"] = ta.SMA(df_copy["close"], timeperiod=20)
        df_copy["ma60"] = ta.SMA(df_copy["close"], timeperiod=60)
        df_copy["macd"], df_copy["macdsignal"], df_copy["macdhist"] = ta.MACD(
            df_copy["close"], fastperiod=12, slowperiod=26, signalperiod=9
        )
        df_copy["rsi14"] = ta.RSI(df_copy["close"], timeperiod=14)
        df_copy["slowk"], df_copy["slowd"] = ta.STOCH(
            df_copy["high"],
            df_copy["low"],
            df_copy["close"],
            fastk_period=9,
            slowk_period=3,
            slowk_matype=0,
            slowd_period=3,
            slowd_matype=0,
        )
        df_copy["fastj"] = 3 * df_copy["slowk"] - 2 * df_copy["slowd"]
        df_copy["upperband"], df_copy["middleband"], df_copy["lowerband"] = ta.BBANDS(
            df_copy["close"], timeperiod=20, nbdevup=2, nbdevdn=2, matype=0
        )
        df_copy["volume_ma5"] = ta.SMA(df_copy["volume"], timeperiod=5)
        df_copy["volume_ma10"] = ta.SMA(df_copy["volume"], timeperiod=10)
        return df_copy.dropna()

    def _integrate_news_policy_analysis(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        集成新闻和政策分析。
        """
        df_copy = df.copy()
        df_copy["news_impact"] = 0.0
        df_copy["policy_impact"] = 0.0

        for date in df_copy.index:
            try:
                current_date = pd.to_datetime(date).date()
                news_impacts = self.news_analyzer.get_news_impact_on_date(current_date)
                if news_impacts:
                    avg_news_impact = sum(
                        impact["impact_score"] * (1 if impact["sentiment"] > 0 else -1) for impact in news_impacts
                    ) / len(news_impacts)
                    df_copy.at[date, "news_impact"] = avg_news_impact

                policy_impact = self.news_analyzer.get_policy_impact_on_sector("科技", current_date)
                df_copy.at[date, "policy_impact"] = policy_impact
            except Exception as e:
                self.logger.error(f"处理日期 {date} 的新闻政策分析时出错: {e}")
                continue
        return df_copy

    def create_environment(self, data: pd.DataFrame) -> TradingEnv:
        """
        根据提供的数据创建交易环境。

        Args:
            data (pd.DataFrame): 用于环境设置的市场数据。

        Returns:
            TradingEnv: 配置好的交易环境实例。
        """
        self.env = TradingEnv(
            data,
            window_size=self.config.get("window_size", 30),
            initial_balance=self.config.get("initial_balance", 100000),
            risk_params=self.config.get("risk_params", {}),  # 从配置中获取风险参数
        )
        self.logger.info("交易环境创建成功。")
        return self.env

    def train_model(self, data: pd.DataFrame) -> Union[PPO, None]:
        """
        训练模型，并选择最佳模型。
        当前实现是训练两个PPO模型并选择表现更好的一个。

        Args:
            data (pd.DataFrame): 训练数据。

        Returns:
            Union[PPO, None]: 选择的最佳PPO模型，如果训练失败则返回None
        """
        if self.env is None:
            self.create_environment(data)

        self.logger.info("开始训练 PPO 模型...")
        ppo_model = PPO(
            "MlpPolicy",
            self.env,
            verbose=0,
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            gamma=0.99,
            ent_coef=0.01,
            clip_range=0.2,
        )
        ppo_model.learn(total_timesteps=self.config.get("total_timesteps", 10000))
        self.models["ppo"] = ppo_model

        self.logger.info("开始训练第二个PPO模型作为备选...")
        ppo2_model = PPO(
            "MlpPolicy",
            self.env,
            verbose=0,
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            gamma=0.99,
            ent_coef=0.01,
            clip_range=0.2,
        )
        ppo2_model.learn(total_timesteps=self.config.get("total_timesteps", 10000))
        self.models["ppo2"] = ppo2_model

        # 评估并选择最佳模型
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

    def predict(self, observation: np.ndarray) -> np.ndarray:
        """
        使用训练好的模型进行决策。

        Args:
            observation (np.ndarray): 当前的市场观察数据。

        Returns:
            np.ndarray: 模型预测的动作。
        """
        if not self.is_trained or self.best_model is None:
            self.logger.warning("模型尚未训练，无法进行决策。返回默认动作（持有）。")
            return np.array([0])  # 默认动作：持有

        action, _ = self.best_model.predict(observation, deterministic=True)

        # 获取当前日期
        # 注意：在真实交易循环中，这个日期应该从环境或者数据源获取
        current_date = pd.Timestamp.now().date()

        # 获取新闻和政策影响
        news_impacts = self.news_analyzer.get_news_impact_on_date(current_date)
        policy_impact = self.news_analyzer.get_policy_impact_on_sector("科技", current_date)

        # 计算综合新闻影响
        news_impact_score = 0
        if news_impacts:
            news_impact_score = sum(
                impact["impact_score"] * (1 if impact["sentiment"] > 0 else -1) for impact in news_impacts
            ) / len(news_impacts)

        # 基于新闻和政策影响调整决策
        # 动作空间: 0-持有, 1-买入, 2-卖出
        # 如果有强烈的正面新闻影响，考虑增加买入概率
        if news_impact_score > 0.5 and action[0] != 1:
            self.logger.info(f"强烈正面新闻影响 ({news_impact_score}), 调整决策为买入")
            action[0] = 1
        # 如果有强烈的负面新闻影响，考虑增加卖出概率
        elif news_impact_score < -0.5 and action[0] != 2:
            self.logger.info(f"强烈负面新闻影响 ({news_impact_score}), 调整决策为卖出")
            action[0] = 2

        # 如果有强烈的正面政策影响，考虑增加买入概率
        if policy_impact > 0.7 and action[0] != 1:
            self.logger.info(f"强烈正面政策影响 ({policy_impact}), 调整决策为买入")
            action[0] = 1
        # 如果有强烈的负面政策影响，考虑增加卖出概率
        elif policy_impact < -0.7 and action[0] != 2:
            self.logger.info(f"强烈负面政策影响 ({policy_impact}), 调整决策为卖出")
            action[0] = 2

        return action

    def save_model(self, file_path: str) -> None:
        """
        保存模型和相关参数到指定路径。

        Args:
            file_path (str): 模型保存路径。
        """
        if self.best_model is None:
            self.logger.error("没有可供保存的最佳模型。")
            raise ValueError("没有可供保存的最佳模型。")

        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        model_file = f"{file_path}.zip"
        config_file = f"{file_path}_config.json"

        self.best_model.save(model_file)
        self.config_manager.save_config(self.config, config_file)
        self.logger.info(f"模型已保存到 {model_file}，配置已保存到 {config_file}")

    def load_model(self, file_path: str) -> None:
        """
        从指定路径加载模型和相关参数。

        Args:
            file_path (str): 模型加载路径。
        """
        model_file = f"{file_path}.zip"
        config_file = f"{file_path}_config.json"

        if not os.path.exists(model_file):
            self.logger.error(f"模型文件不存在: {model_file}")
            raise FileNotFoundError(f"模型文件不存在: {model_file}")

        # 加载配置
        if os.path.exists(config_file):
            self.config = self.config_manager.load_config(config_file)
            self.logger.info(f"配置已从 {config_file} 加载。")
        else:
            self.logger.warning(f"配置文件 {config_file} 不存在，将使用默认配置。")

        # 加载模型
        self.best_model = PPO.load(model_file)
        self.is_trained = True
        self.logger.info(f"模型已从 {model_file} 加载。")


if __name__ == "__main__":
    # 配置日志
    from core.logging.log_config import log_config

    log_config.setup_logging()

    # 创建 StableTrader 实例
    config_relative_path = os.path.join(os.getcwd(), "config", "trader_configs", "stable_config.json")
    trader = StableTrader(
        trader_id="stable_trader_001",
        version="1.0.0",
        config_path=config_relative_path,
    )

    # 加载并准备数据
    data_loader = trader.data_loader
    try:
        # 假设我们有一个数据加载器可以获取数据
        market_data = data_loader.load_data(
            symbol="AAPL", start_date="2022-01-01", end_date="2023-01-01", source="local"
        )
        prepared_data = trader.prepare_data(market_data)

        # 训练模型
        trader.train_model(prepared_data)

        # 保存模型
        model_path = os.path.join(trader.vc.get_model_dir(), f"{trader.trader_id}_{trader.version}")
        trader.save_model(model_path)

        # 加载模型（用于验证）
        trader.load_model(model_path)

        # 创建评估环境
        eval_env = trader.create_environment(prepared_data)

        # 评估模型性能
        mean_reward, std_reward = evaluate_policy(trader.best_model, eval_env, n_eval_episodes=10)
        print(f"评估结果 -> 平均奖励: {mean_reward:.2f} +/- {std_reward:.2f}")

        # 模拟决策
        obs, _ = eval_env.reset()
        for _ in range(100):
            action = trader.predict(obs)
            obs, _, _, _, _ = eval_env.step(action)
            print(f"决策动作: {action}")

    except Exception as e:
        logger.error(f"在 __main__ 执行过程中发生错误: {e}", exc_info=True)
