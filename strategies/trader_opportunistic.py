import json
import os
import random

from collections import deque
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.optim as optim

from sklearn.preprocessing import StandardScaler

from config.config_manager import ConfigManager
from core.governance.version_control import get_git_commit_hash
from data.clean_transform import DataCleaner
from data.data_loader import DataLoader
from data.data_processor import DataProcessor
from utils.log_config import get_logger

# 配置logger
logger = get_logger(__name__)

gpu_available = torch.cuda.is_available()

global_device = torch.device("cuda" if gpu_available else "cpu")


class OpportunityTradingEnv:
    """
    机会型交易环境类，专为高盈亏比、高确定性策略设计
    整合大盘、板块、资金流和个股数据进行决策
    """

    def __init__(
        self,
        stock_data,
        market_data,
        sector_data,
        fund_flow_data,
        risk_manager=None,
        trader_id=None,
        config=None,
    ):
        self.config = config or {}
        self.stock_data = stock_data
        self.market_data = market_data
        self.sector_data = sector_data
        self.fund_flow_data = fund_flow_data
        self.window_size = self.config.get("window_size", 60)
        self.transaction_cost = self.config.get("transaction_cost", 0.0015)
        self.current_step = self.window_size
        self.total_steps = len(stock_data) - 1
        self.portfolio_value = 1.0  # 初始资产值
        self.cash = 1.0
        self.shares_held = 0
        self.buy_price = 0
        self.prev_portfolio_value = 1.0
        self.win_rate = 0
        self.wins = 0
        self.trades = 0

        # 从配置中读取指标参数
        indicator_config = self.config.get("indicators", {})
        self.volatility_window = indicator_config.get("volatility_window", 20)
        self.mom_window = indicator_config.get("mom_window", 20)
        self.rsi_window = indicator_config.get("rsi_window", 14)
        self.macd_fast = indicator_config.get("macd_fast", 12)
        self.macd_slow = indicator_config.get("macd_slow", 26)
        self.macd_signal = indicator_config.get("macd_signal", 9)
        self.bb_window = indicator_config.get("bb_window", 20)
        self.bb_std = indicator_config.get("bb_std", 2)
        self.market_trend_window = indicator_config.get("market_trend_window", 50)
        self.sector_mom_window = indicator_config.get("sector_mom_window", 20)

        self.risk_free_rate = self.config.get("risk_free_rate_annual", 0.02) / 252  # 日无风险利率

        # 风险管理器相关
        self.risk_manager = risk_manager
        self.trader_id = trader_id
        # 获取初始风险参数
        self.risk_params = (
            self.risk_manager.get_trader_risk_params(self.trader_id) if self.risk_manager and self.trader_id else {}
        )
        # 性能历史记录
        self.performance_history = []

        logger.info(f"机会型交易环境初始化完成，交易员ID: {self.trader_id}")

        # 计算技术指标
        self._calculate_indicators()

        # 标准化器
        self.scaler = StandardScaler()
        self._fit_scaler()

    def _calculate_indicators(self):
        """计算各种技术指标，包括大盘、板块和个股层面"""
        # 个股指标
        self.stock_data["return"] = self.stock_data["close"].pct_change()
        self.stock_data["volatility"] = self.stock_data["return"].rolling(self.volatility_window).std() * np.sqrt(252)
        self.stock_data["mom"] = self.stock_data["close"].pct_change(self.mom_window)
        self.stock_data["rsi"] = self._calculate_rsi(self.stock_data["close"], self.rsi_window)
        self.stock_data["macd"], self.stock_data["macd_signal"], _ = self._calculate_macd(
            self.stock_data["close"],
            fast_window=self.macd_fast,
            slow_window=self.macd_slow,
            signal_window=self.macd_signal,
        )
        upper, middle, lower = self._calculate_bollinger_bands(
            self.stock_data["close"], window=self.bb_window, num_std=self.bb_std
        )
        self.stock_data["bb_upper"] = upper
        self.stock_data["bb_middle"] = middle
        self.stock_data["bb_lower"] = lower

        # 大盘指标
        self.market_data["return"] = self.market_data["close"].pct_change()
        self.market_data["volatility"] = self.market_data["return"].rolling(self.volatility_window).std() * np.sqrt(252)
        self.market_data["trend"] = np.where(
            self.market_data["close"] > self.market_data["close"].rolling(self.market_trend_window).mean(), 1, 0
        )

        # 板块指标
        self.sector_data["return"] = self.sector_data["close"].pct_change()
        self.sector_data["relative_strength"] = self.sector_data["return"] - self.market_data["return"]
        self.sector_data["momentum"] = self.sector_data["close"].pct_change(self.sector_mom_window)

        # 资金流指标（优先使用派生字段，兜底回退到 in/out 计算）
        if "net_flow" not in self.fund_flow_data.columns:
            self.fund_flow_data["net_flow"] = self.fund_flow_data.get("in_flow", 0) - self.fund_flow_data.get(
                "out_flow", 0
            )
        if "flow_ratio" not in self.fund_flow_data.columns:
            self.fund_flow_data["flow_ratio"] = self.fund_flow_data["net_flow"] / self.fund_flow_data["market_cap"]

        # 填充NaN值
        self.stock_data.fillna(0, inplace=True)
        self.market_data.fillna(0, inplace=True)
        self.sector_data.fillna(0, inplace=True)
        self.fund_flow_data.fillna(0, inplace=True)

    def _calculate_rsi(self, prices, window):
        """计算相对强弱指数"""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=window).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=window).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def _calculate_macd(self, prices, fast_window=12, slow_window=26, signal_window=9):
        """计算MACD"""
        fast_ema = prices.ewm(span=fast_window, adjust=False).mean()
        slow_ema = prices.ewm(span=slow_window, adjust=False).mean()
        macd = fast_ema - slow_ema
        signal = macd.ewm(span=signal_window, adjust=False).mean()
        histogram = macd - signal
        return macd, signal, histogram

    def _calculate_bollinger_bands(self, prices, window=20, num_std=2):
        """计算布林带"""
        rolling_mean = prices.rolling(window=window).mean()
        rolling_std = prices.rolling(window=window).std()
        upper_band = rolling_mean + (rolling_std * num_std)
        lower_band = rolling_mean - (rolling_std * num_std)
        return upper_band, rolling_mean, lower_band

    def _fit_scaler(self):
        """拟合标准化器"""
        # 收集所有特征数据用于拟合标准化器
        features = []
        for i in range(self.window_size, self.total_steps):
            state = self._get_state(i)
            features.append(state)
        features = np.array(features)
        self.scaler.fit(features)

    def _get_state(self, step):
        """获取当前状态，整合多种数据源"""
        # 确保所有数据对齐到相同的日期
        date = self.stock_data.index[step]

        # 个股数据窗口
        stock_window = self.stock_data.iloc[step - self.window_size : step][
            ["close", "volume", "return", "volatility", "mom", "rsi", "macd", "bb_upper", "bb_lower"]
        ]

        # 大盘数据 (最新值)
        market_row = self.market_data.loc[self.market_data.index <= date].iloc[-1][["return", "volatility", "trend"]]

        # 板块数据 (最新值)
        sector_row = self.sector_data.loc[self.sector_data.index <= date].iloc[-1][
            ["return", "relative_strength", "momentum"]
        ]

        # 资金流数据 (最新值)
        fund_flow_row = self.fund_flow_data.loc[self.fund_flow_data.index <= date].iloc[-1][["net_flow", "flow_ratio"]]

        # 展平股票窗口数据
        stock_flat = stock_window.values.flatten()

        # 组合所有特征
        state = np.concatenate(
            [
                stock_flat,
                market_row.values,
                sector_row.values,
                fund_flow_row.values,
                [self.portfolio_value, self.cash, self.shares_held],
            ]
        )

        return state

    def reset(self):
        """重置环境"""
        self.current_step = self.window_size
        self.portfolio_value = 1.0
        self.cash = 1.0
        self.shares_held = 0
        self.buy_price = 0
        self.max_drawdown = 0
        self.prev_portfolio_value = 1.0
        self.win_rate = 0
        self.wins = 0
        self.trades = 0
        return self.scaler.transform([self._get_state(self.current_step)])[0]

    def step(self, action):
        """执行动作并返回下一个状态、奖励和完成标志"""
        # 当前股价
        current_price = self.stock_data.iloc[self.current_step]["close"]
        terminated = False
        reward = 0

        # 定期更新风险参数
        if self.risk_manager and self.current_step % 50 == 0:
            self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
            logger.info(f"更新交易员 {self.trader_id} 的风险参数: {self.risk_params}")

        # 执行动作
        # 0: 持有, 1: 买入, 2: 卖出
        if action == 1 and self.shares_held == 0:  # 买入
            # 检查仓位限制
            # 优先使用风险参数；若未提供，则从 risk_manager.config 读取统一的 max_position_size（安全回退 0.1）
            max_position_size = self.risk_params.get("max_position_size") if hasattr(self, "risk_params") else None
            if max_position_size is None:
                max_position_size = float(getattr(self.risk_manager, "config", {}).get("max_position_size", 0.1))

            # 获取板块加成系数
            sector_boost = 1.0
            if hasattr(self.risk_manager, "env_threshold_mapper") and self.risk_manager.env_threshold_mapper:
                sector_boosts = self.risk_manager.env_threshold_mapper.get_sector_boosts()
                # 假设我们知道当前股票所属板块
                # 在实际应用中，这里应该根据当前交易的股票获取其所属板块
                # 为简化示例，我们假设存在一个get_stock_sector方法
                # sector = self.get_stock_sector()
                # 这里使用' technology'作为示例板块
                sector = "technology"
                sector_boost = sector_boosts.get(sector, 1.0)

            # 应用板块加成后的最大仓位
            adjusted_max_position_size = max_position_size * sector_boost
            proposed_position_value = self.cash * adjusted_max_position_size
            position_ratio = proposed_position_value / self.portfolio_value

            if position_ratio <= adjusted_max_position_size:
                self.shares_held = proposed_position_value / current_price
                self.buy_price = current_price
                self.cash -= proposed_position_value
                self.trades += 1
                # 扣除交易成本
                self.shares_held *= 1 - self.transaction_cost
                logger.debug(f"买入: {self.shares_held}股，价格: {current_price}")
            else:
                logger.warning(f"超过仓位限制，无法买入: {position_ratio:.2%} > {max_position_size:.2%}")
                reward -= 1  # 惩罚违反风险限制的行为

        elif action == 2 and self.shares_held > 0:  # 卖出
            # 检查止损止盈
            take_profit = self.risk_params.get("take_profit", 0.1)  # 默认10%
            stop_loss = self.risk_params.get("stop_loss", 0.05)  # 默认5%

            price_change = (current_price - self.buy_price) / self.buy_price

            # 计算是否应该卖出（达到止盈或止损）
            should_sell = False
            if price_change >= take_profit:
                should_sell = True
                logger.info(f"达到止盈: {price_change:.2%} >= {take_profit:.2%}")
                reward += 2  # 止盈奖励
            elif price_change <= -stop_loss:
                should_sell = True
                logger.info(f"达到止损: {price_change:.2%} <= {-stop_loss:.2%}")
                reward -= 2  # 止损惩罚

            if should_sell or action == 2:
                self.cash += self.shares_held * current_price
                # 扣除交易成本
                self.cash *= 1 - self.transaction_cost
                self.shares_held = 0
                self.trades += 1

                # 计算是否盈利
                if self.cash > self.portfolio_value:
                    self.wins += 1
                    reward += 1  # 盈利奖励
                else:
                    reward -= 1  # 亏损惩罚

        # 更新资产价值
        new_portfolio_value = self.cash + self.shares_held * current_price
        daily_return = (new_portfolio_value / self.portfolio_value) - 1
        self.portfolio_value = new_portfolio_value

        # 计算最大回撤
        drawdown = (self.prev_portfolio_value - self.portfolio_value) / self.prev_portfolio_value
        max_drawdown = self.risk_params.get("max_drawdown", 0.1)  # 默认10%
        if drawdown > max_drawdown:
            logger.warning(f"超过最大回撤限制，当前回撤: {drawdown:.2%} > {max_drawdown:.2%}")
            terminated = True  # 终止交易
            reward -= 10  # 严厉惩罚

        # 更新最大资产值
        if self.portfolio_value > self.prev_portfolio_value:
            self.prev_portfolio_value = self.portfolio_value

        # 计算夏普比率 (简化版)
        excess_return = daily_return - self.risk_free_rate
        sharpe_ratio = (
            excess_return / (self.stock_data["return"].std() + 1e-8) if self.stock_data["return"].std() > 0 else 0
        )

        # 计算胜率
        if self.trades > 0:
            self.win_rate = self.wins / self.trades
        else:
            self.win_rate = 0

        # 综合奖励: 高盈亏比、高确定性、控制回撤
        reward += 0.3 * daily_return + 0.2 * sharpe_ratio + 0.3 * self.win_rate - 0.2 * drawdown

        # 定期记录和反馈性能
        if self.risk_manager and self.current_step % 10 == 0:
            # 更新市场波动性
            market_volatility = (
                self.market_data["volatility"].iloc[self.current_step]
                if self.current_step < len(self.market_data)
                else 0
            )
            self.risk_manager.update_market_volatility(market_volatility)

            # 记录性能
            performance = {
                "date": self.stock_data.index[self.current_step].strftime("%Y-%m-%d"),
                "portfolio_value": self.portfolio_value,
                "daily_return": daily_return,
                "max_drawdown": drawdown,
                "sharpe_ratio": sharpe_ratio,
                "win_rate": self.win_rate,
                "trades": self.trades,
            }
            self.performance_history.append(performance)

            # 反馈性能给风险管理器
            self.risk_manager.update_trader_performance(self.trader_id, performance)

            # 每50步进行一次学习
            if self.current_step % 50 == 0:
                self.risk_manager.learn_from_performance(self.trader_id)

        # 移动到下一步
        self.current_step += 1
        done = self.current_step >= self.total_steps - 1 or terminated

        # 获取下一个状态
        next_state = self.scaler.transform([self._get_state(self.current_step)])[0] if not done else None

        return next_state, reward, done


class EnhancedPPO(nn.Module):
    """增强型PPO模型，专为机会型交易设计"""

    def __init__(self, state_dim, action_dim, hidden_dim=256, lr=3e-4):
        super().__init__()

        # 特征提取网络
        self.feature_extractor = nn.Sequential(
            nn.Linear(state_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.LeakyReLU(0.1),
            nn.Linear(hidden_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.LeakyReLU(0.1),
        )

        # 策略网络 (演员)
        self.actor = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.LeakyReLU(0.1),
            nn.Linear(hidden_dim, action_dim),
            nn.Softmax(dim=-1),
        )

        # 价值网络 (评论家)
        self.critic = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim), nn.LayerNorm(hidden_dim), nn.LeakyReLU(0.1), nn.Linear(hidden_dim, 1)
        )

        self.optimizer = optim.Adam(self.parameters(), lr=lr)
        self.policy_old = None

    def forward(self, state):
        features = self.feature_extractor(state)
        action_probs = self.actor(features)
        state_value = self.critic(features)
        return action_probs, state_value

    def act(self, state, memory=None):
        state = torch.FloatTensor(state).to(global_device)
        action_probs, _ = self.forward(state)
        dist = torch.distributions.Categorical(action_probs)
        action = dist.sample()

        if memory is not None:
            memory.states.append(state)
            memory.actions.append(action)
            memory.logprobs.append(dist.log_prob(action))

        return action.item()


class SAC(nn.Module):
    """软Actor-Critic模型，用于机会型交易的补充"""

    def __init__(self, state_dim, action_dim, hidden_dim=256, lr=3e-4, alpha=0.2):
        super().__init__()

        self.actor = nn.Sequential(
            nn.Linear(state_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 2 * action_dim),
        )

        self.critic_q1 = nn.Sequential(
            nn.Linear(state_dim + action_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 1),
        )

        self.critic_q2 = nn.Sequential(
            nn.Linear(state_dim + action_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 1),
        )

        self.target_critic_q1 = nn.Sequential(
            nn.Linear(state_dim + action_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 1),
        )

        self.target_critic_q2 = nn.Sequential(
            nn.Linear(state_dim + action_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 1),
        )

        # 复制参数到目标网络
        for target_param, param in zip(self.target_critic_q1.parameters(), self.critic_q1.parameters()):
            target_param.data.copy_(param.data)

        for target_param, param in zip(self.target_critic_q2.parameters(), self.critic_q2.parameters()):
            target_param.data.copy_(param.data)

        self.actor_optimizer = optim.Adam(self.actor.parameters(), lr=lr)
        self.critic_q1_optimizer = optim.Adam(self.critic_q1.parameters(), lr=lr)
        self.critic_q2_optimizer = optim.Adam(self.critic_q2.parameters(), lr=lr)

        self.alpha = alpha
        self.target_entropy = -action_dim
        self.log_alpha = torch.zeros(1, requires_grad=True, device=global_device)
        self.alpha_optimizer = optim.Adam([self.log_alpha], lr=lr)

    def forward(self, state):
        mean, log_std = torch.chunk(self.actor(state), 2, dim=-1)
        log_std = torch.clamp(log_std, min=-20, max=2)
        std = log_std.exp()
        return mean, std

    def act(self, state, memory=None, deterministic=False):
        state = torch.FloatTensor(state).to(global_device)
        mean, std = self.forward(state)
        dist = torch.distributions.Normal(mean, std)

        action = mean if deterministic else dist.rsample()

        log_prob = dist.log_prob(action).sum(dim=-1, keepdim=True)
        action = torch.tanh(action)

        if memory is not None:
            memory.states.append(state)
            memory.actions.append(action)
            memory.logprobs.append(log_prob)

        return action.cpu().detach().numpy()


class Memory:
    """存储训练数据的缓冲区"""

    def __init__(self):
        self.states = []
        self.actions = []
        self.rewards = []
        self.logprobs = []
        self.is_terminals = []

    def clear_memory(self):
        del self.states[:]
        del self.actions[:]
        del self.rewards[:]
        del self.logprobs[:]
        del self.is_terminals[:]


class OpportunisticTrader:
    """
    机会型交易员类，专注于高盈亏比和相对高确定性的交易机会
    综合大盘、板块、资金和个股数据进行决策
    """

    def __init__(self, ticker=None, market_index="000001.SH", sector_index=None, use_ensemble=True, config=None):
        self.ticker = ticker
        self.market_index = market_index
        self.sector_index = sector_index if sector_index else market_index
        self.use_ensemble = use_ensemble

        # --- HPO 参数化改造 ---
        # 为强化学习相关的关键参数提供默认值，并允许外部配置覆盖
        default_config = {
            # OpportunityTradingEnv
            "window_size": 60,
            "transaction_cost": 0.0015,
            # PPO training
            "ppo_episodes": 1000,
            "ppo_max_steps": 1000,
            "ppo_update_timestep": 200,
            "ppo_gamma": 0.99,
            "ppo_eps_clip": 0.2,
            "ppo_k_epochs": 4,
            "ppo_beta_entropy": 0.01,
            # SAC training
            "sac_episodes": 1000,
            "sac_max_steps": 1000,
            "sac_batch_size": 64,
            "sac_gamma": 0.99,
            "sac_tau": 0.005,
            "sac_update_interval": 1,
            # continuous_to_discrete
            "action_threshold_sell": -0.33,
            "action_threshold_buy": 0.33,
        }
        passed_config = config or {}
        self.config = {**default_config, **passed_config}
        # --- HPO 参数化改造 END ---

        self.cm = ConfigManager.get_instance()
        self.data_loader = DataLoader(config_manager=self.cm)
        self.data_cleaner = DataCleaner()
        self.data_processor = DataProcessor(config_manager=self.cm)
        self.models = {}
        self.env = None
        self.memory = Memory()
        self.best_reward = -np.inf
        self.model_dir = os.path.join("models", "opportunistic_trader")
        os.makedirs(self.model_dir, exist_ok=True)

    def save_model(self, model_type="ppo"):
        """保存模型及其元数据"""
        if model_type not in self.models:
            logger.error(f"不支持的模型类型: {model_type}")
            return

        model = self.models[model_type]
        model_path = os.path.join(self.model_dir, f"{model_type}_best.pth")
        torch.save(model.state_dict(), model_path)
        logger.info(f"模型已保存至: {model_path}")

        # 保存元数据
        metadata = {
            "saved_at": datetime.now().isoformat(),
            "git_commit_hash": get_git_commit_hash(),
            "model_class": model.__class__.__name__,
            "config": self.config,
        }
        meta_path = os.path.join(self.model_dir, f"{model_type}_best_meta.json")
        with open(meta_path, "w") as f:
            json.dump(metadata, f, indent=4)
        logger.info(f"模型元数据已保存至: {meta_path}")

    def prepare_data(self, start_date="2018-01-01", end_date=None):
        """准备交易数据，包括个股、大盘、板块的日线和分钟级数据以及资金流数据"""

        end_date = end_date or datetime.now().strftime("%Y-%m-%d")

        # 获取配置化的分钟频率，默认使用30分钟（如果启用）
        minute_freq = self.data_loader.get_preferred_minute_frequency()
        if minute_freq == "daily":
            logger.info("分钟级数据未启用，仅使用日线数据")
            minute_freq = None

        logger.info(f"策略数据准备开始，使用频率: 日线 + {minute_freq if minute_freq else '无分钟级'}")

        # 获取个股数据（日线和分钟级）
        stock_daily_data = self.data_loader.load_stock_data(self.ticker, start_date, end_date, frequency="daily")

        stock_minute_data = None
        if minute_freq:
            try:
                stock_minute_data = self.data_loader.load_stock_data(
                    self.ticker, start_date, end_date, frequency=minute_freq
                )
            except Exception as e:
                logger.warning(f"股票分钟级数据加载失败: {e}")

        # 获取大盘数据（日线和分钟级）
        market_daily_data = self.data_loader.load_index_data(self.market_index, start_date, end_date)
        market_minute_data = None
        if minute_freq:
            try:
                market_minute_data = self.data_loader.load_index_data(
                    self.market_index, start_date, end_date, frequency=minute_freq
                )
            except Exception as e:
                logger.warning(f"大盘分钟级数据加载失败: {e}")

        # 获取板块数据（日线和分钟级）
        sector_daily_data = self.data_loader.load_index_data(self.sector_index, start_date, end_date)
        sector_minute_data = None
        if minute_freq:
            try:
                sector_minute_data = self.data_loader.load_index_data(
                    self.sector_index, start_date, end_date, frequency=minute_freq
                )
            except Exception as e:
                logger.warning(f"板块分钟级数据加载失败: {e}")

        # 获取资金流数据
        fund_flow_data = None  # Default to None

        try:
            logger.info("Attempting to load and clean fund flow data.")
            fund_flow_data_raw = self.data_loader.load_fund_flow_data(self.ticker, start_date, end_date)
            fund_flow_data = self.data_processor.clean_data(fund_flow_data_raw, data_type="margin")
            logger.info("Successfully loaded and cleaned fund flow data.")
        except Exception as e:
            logger.warning(f"Fund flow data loading/cleaning failed: {e}. Using fallback data.")
            # 如果没有资金流数据，创建一个与股票数据索引对齐的空DataFrame
            fund_flow_data = pd.DataFrame(
                0, index=stock_daily_data.index, columns=["in_flow", "out_flow", "market_cap"]
            )

        # 统一计算资金流派生指标
        fund_flow_data = self.data_processor.add_moneyflow_indicators(fund_flow_data)

        # 清洗其他数据
        stock_daily_data = self.data_processor.clean_data(stock_daily_data, data_type="daily")
        market_daily_data = self.data_processor.clean_data(market_daily_data, data_type="index_daily")
        sector_daily_data = self.data_processor.clean_data(sector_daily_data, data_type="index_daily")

        # 对齐所有数据的日期
        all_dates = stock_daily_data.index.intersection(market_daily_data.index)
        all_dates = all_dates.intersection(sector_daily_data.index)
        all_dates = all_dates.intersection(fund_flow_data.index)

        stock_daily_data = stock_daily_data.loc[all_dates]
        market_daily_data = market_daily_data.loc[all_dates]
        sector_daily_data = sector_daily_data.loc[all_dates]
        fund_flow_data = fund_flow_data.loc[all_dates]

        return (
            stock_daily_data,
            stock_minute_data,  # 替换原来的硬编码15min数据
            market_daily_data,
            market_minute_data,  # 替换原来的硬编码15min数据
            sector_daily_data,
            sector_minute_data,  # 替换原来的硬编码15min数据
            fund_flow_data,
        )

    def create_environment(
        self,
        stock_daily_data,
        stock_15min_data,
        market_daily_data,
        market_15min_data,
        sector_daily_data,
        sector_15min_data,
        fund_flow_data,
    ):
        """创建交易环境"""
        self.env = OpportunityTradingEnv(
            stock_data=stock_daily_data,
            market_data=market_daily_data,
            sector_data=sector_daily_data,
            fund_flow_data=fund_flow_data,
            trader_id="B",  # 标识为Trader B
            config=self.config,  # 传递完整的配置字典
        )
        return self.env

    def initialize_models(self, state_dim, action_dim=3):
        """初始化交易模型"""
        # 初始化PPO模型
        self.models["ppo"] = EnhancedPPO(state_dim, action_dim).to(global_device)
        self.models["ppo"].policy_old = EnhancedPPO(state_dim, action_dim).to(global_device)
        self.models["ppo"].policy_old.load_state_dict(self.models["ppo"].state_dict())

        # 初始化SAC模型
        self.models["sac"] = SAC(state_dim, action_dim).to(global_device)

    def train_ppo(
        self,
        episodes=1000,
        max_steps=1000,
        update_timestep=200,
        gamma=0.99,
        eps_clip=0.2,
        k_epochs=4,
        beta_entropy=0.01,
    ):
        """训练PPO模型"""
        if not self.env or "ppo" not in self.models:
            print("环境或模型未初始化")
            return

        ppo = self.models["ppo"]
        timestep = 0
        total_rewards = []

        for episode in range(episodes):
            state = self.env.reset()
            episode_reward = 0

            for _ in range(max_steps):
                timestep += 1

                # 选择动作
                action = ppo.act(state, self.memory)

                # 执行动作
                state, reward, done = self.env.step(action)
                episode_reward += reward

                # 存储奖励
                self.memory.rewards.append(reward)
                self.memory.is_terminals.append(done)

                # 更新PPO模型
                if timestep % update_timestep == 0:
                    self._update_ppo(gamma, eps_clip, k_epochs, beta_entropy)
                    self.memory.clear_memory()
                    timestep = 0

                if done:
                    break

            total_rewards.append(episode_reward)
            avg_reward = np.mean(total_rewards[-100:])

            if episode % 10 == 0:
                print(f"Episode {episode}, Reward: {episode_reward:.2f}, Avg Reward: {avg_reward:.2f}")
                print(f"Win Rate: {self.env.win_rate:.2f}, Max Drawdown: {self.env.max_drawdown:.2f}")

            # 保存最佳模型
            if avg_reward > self.best_reward:
                self.best_reward = avg_reward
                self.save_model("ppo")

        # 绘制训练曲线
        self._plot_training_curve(total_rewards, "PPO Training Curve")

    def _update_ppo(self, gamma, eps_clip, k_epochs, beta_entropy):
        """更新PPO模型"""
        ppo = self.models["ppo"]

        # 计算折扣奖励
        rewards = []
        discounted_reward = 0
        for reward, is_terminal in zip(reversed(self.memory.rewards), reversed(self.memory.is_terminals)):
            if is_terminal:
                discounted_reward = 0
            discounted_reward = reward + (gamma * discounted_reward)
            rewards.insert(0, discounted_reward)

        # 标准化奖励
        rewards = torch.tensor(rewards, dtype=torch.float32).to(global_device)
        rewards = (rewards - rewards.mean()) / (rewards.std() + 1e-5)

        # 将列表转换为张量
        old_states = torch.stack(self.memory.states).to(global_device).detach()
        old_actions = torch.stack(self.memory.actions).to(global_device).detach()
        old_logprobs = torch.stack(self.memory.logprobs).to(global_device).detach()

        # 优化策略，进行K次迭代
        for _ in range(k_epochs):
            # 评估旧策略
            logprobs, state_values = ppo(old_states)
            state_values = torch.squeeze(state_values)

            # 计算优势
            advantages = rewards - state_values.detach()

            # 计算概率比
            logprobs = logprobs.gather(1, old_actions.unsqueeze(1))
            ratio = torch.exp(logprobs - old_logprobs.detach())

            # 计算PPO损失
            surr1 = ratio * advantages
            surr2 = torch.clamp(ratio, 1 - eps_clip, 1 + eps_clip) * advantages
            actor_loss = -torch.min(surr1, surr2).mean()

            # 计算评论家损失
            critic_loss = nn.MSELoss()(state_values, rewards)

            # 计算熵奖励，鼓励探索
            dist = torch.distributions.Categorical(torch.exp(logprobs))
            entropy = dist.entropy().mean()
            loss = actor_loss + 0.5 * critic_loss - beta_entropy * entropy

            # 反向传播和优化
            ppo.optimizer.zero_grad()
            loss.backward()
            ppo.optimizer.step()

        # 更新旧策略
        ppo.policy_old.load_state_dict(ppo.state_dict())

    def train_sac(self, episodes=1000, max_steps=1000, batch_size=64, gamma=0.99, tau=0.005, update_interval=1):
        """训练SAC模型"""
        if not self.env or "sac" not in self.models:
            print("环境或模型未初始化")
            return

        sac = self.models["sac"]
        replay_buffer = deque(maxlen=100000)
        total_rewards = []

        for episode in range(episodes):
            state = self.env.reset()
            episode_reward = 0

            for step in range(max_steps):
                # 选择动作
                action = sac.act(state, deterministic=False)
                action = np.clip(action, -1, 1)
                # 转换连续动作到离散动作
                discrete_action = self._continuous_to_discrete(action)

                # 执行动作
                next_state, reward, done = self.env.step(discrete_action)
                episode_reward += reward

                # 存储到回放缓冲区
                replay_buffer.append((state, action, reward, next_state, done))

                # 更新SAC模型
                if len(replay_buffer) > batch_size and step % update_interval == 0:
                    self._update_sac(replay_buffer, batch_size, gamma, tau)

                state = next_state

                if done:
                    break

            total_rewards.append(episode_reward)
            avg_reward = np.mean(total_rewards[-100:])

            if episode % 10 == 0:
                print(f"SAC Episode {episode}, Reward: {episode_reward:.2f}, Avg Reward: {avg_reward:.2f}")
                print(f"Win Rate: {self.env.win_rate:.2f}, Max Drawdown: {self.env.max_drawdown:.2f}")

            # 保存最佳模型
            if avg_reward > self.best_reward:
                self.best_reward = avg_reward
                self.save_model("sac")

        # 绘制训练曲线
        self._plot_training_curve(total_rewards, "SAC Training Curve")

    def _continuous_to_discrete(self, action):
        """将连续动作转换为离散动作"""
        # --- HPO 参数化改造 ---
        # 使用配置化的阈值进行决策
        sell_threshold = self.config.get("action_threshold_sell", -0.33)
        buy_threshold = self.config.get("action_threshold_buy", 0.33)
        # --- HPO 参数化改造 END ---

        # 假设action是一个标量，范围在[-1, 1]
        if action < sell_threshold:
            return 2  # 卖出
        elif action > buy_threshold:
            return 1  # 买入
        else:
            return 0  # 持有

    def _update_sac(self, replay_buffer, batch_size, gamma, tau):
        """更新SAC模型"""
        sac = self.models["sac"]

        # 从回ymptotic_utils.py中采样
        batch = random.sample(replay_buffer, batch_size)
        states, actions, rewards, next_states, dones = zip(*batch)

        states = torch.FloatTensor(np.array(states)).to(global_device)
        actions = torch.FloatTensor(np.array(actions)).to(global_device)
        rewards = torch.FloatTensor(np.array(rewards)).unsqueeze(1).to(global_device)
        next_states = torch.FloatTensor(np.array(next_states)).to(global_device)
        dones = torch.FloatTensor(np.array(dones)).unsqueeze(1).to(global_device)

        # 计算目标Q值
        with torch.no_grad():
            next_mean, next_std = sac.forward(next_states)
            next_dist = torch.distributions.Normal(next_mean, next_std)
            next_actions = next_dist.rsample()
            next_log_probs = next_dist.log_prob(next_actions).sum(dim=-1, keepdim=True)
            next_actions_tanh = torch.tanh(next_actions)

            q1_next_target = sac.target_critic_q1(torch.cat([next_states, next_actions_tanh], dim=-1))
            q2_next_target = sac.target_critic_q2(torch.cat([next_states, next_actions_tanh], dim=-1))
            q_next_target = torch.min(q1_next_target, q2_next_target) - sac.alpha * next_log_probs
            q_target = rewards + (1 - dones) * gamma * q_next_target

        # 计算当前Q值
        q1 = sac.critic_q1(torch.cat([states, actions], dim=-1))
        q2 = sac.critic_q2(torch.cat([states, actions], dim=-1))

        # 计算评论家损失
        critic_q1_loss = nn.MSELoss()(q1, q_target)
        critic_q2_loss = nn.MSELoss()(q2, q_target)

        # 优化评论家
        sac.critic_q1_optimizer.zero_grad()
        critic_q1_loss.backward()
        sac.critic_q1_optimizer.step()

        sac.critic_q2_optimizer.zero_grad()
        critic_q2_loss.backward()
        sac.critic_q2_optimizer.step()

        # 计算演员损失
        mean, std = sac.forward(states)
        dist = torch.distributions.Normal(mean, std)
        actions_sample = dist.rsample()
        log_probs = dist.log_prob(actions_sample).sum(dim=-1, keepdim=True)
        actions_tanh = torch.tanh(actions_sample)

        q1_actor = sac.critic_q1(torch.cat([states, actions_tanh], dim=-1))
        q2_actor = sac.critic_q2(torch.cat([states, actions_tanh], dim=-1))
        q_min_actor = torch.min(q1_actor, q2_actor)

        actor_loss = (sac.alpha * log_probs - q_min_actor).mean()

        # 优化演员
        sac.actor_optimizer.zero_grad()
        actor_loss.backward()
        sac.actor_optimizer.step()

        # 调整温度参数alpha
        alpha_loss = -(sac.log_alpha * (log_probs + sac.target_entropy).detach()).mean()

        sac.alpha_optimizer.zero_grad()
        alpha_loss.backward()
        sac.alpha_optimizer.step()

        sac.alpha = sac.log_alpha.exp().item()

        # 软更新目标网络
        for target_param, param in zip(sac.target_critic_q1.parameters(), sac.critic_q1.parameters()):
            target_param.data.copy_(tau * param.data + (1 - tau) * target_param.data)

        for target_param, param in zip(sac.target_critic_q2.parameters(), sac.critic_q2.parameters()):
            target_param.data.copy_(tau * param.data + (1 - tau) * target_param.data)

    def _plot_training_curve(self, rewards, title):
        """绘制训练曲线"""
        plt.figure(figsize=(12, 6))
        plt.plot(rewards, label="Episode Reward")
        plt.plot(pd.Series(rewards).rolling(10).mean(), label="10-Episode Moving Average")
        plt.xlabel("Episode")
        plt.ylabel("Reward")
        plt.title(title)
        plt.legend()
        plt.savefig(os.path.join(self.model_dir, f"{title.replace(' ', '_')}.png"))
        plt.close()

    def load_model(self, model_type="ppo"):
        """加载预训练模型"""
        if model_type not in self.models:
            logger.error(f"不支持的模型类型: {model_type}")
            return

        model_path = os.path.join(self.model_dir, f"{model_type}_best.pth")
        meta_path = os.path.join(self.model_dir, f"{model_type}_best_meta.json")

        if not os.path.exists(model_path):
            logger.error(f"未找到模型文件: {model_path}")
            return

        if os.path.exists(meta_path):
            with open(meta_path) as f:
                metadata = json.load(f)
            logger.info(f"已加载模型元数据: {meta_path}")

            # 版本校验
            saved_commit_hash = metadata.get("git_commit_hash")
            current_commit_hash = get_git_commit_hash()
            if saved_commit_hash and saved_commit_hash != current_commit_hash:
                logger.warning(
                    f"Git commit hash 不匹配! 模型保存在 {saved_commit_hash}, 当前为 {current_commit_hash}."
                )
        else:
            logger.warning(f"未找到元数据文件: {meta_path}. 将跳过版本校验。")

        try:
            self.models[model_type].load_state_dict(torch.load(model_path, map_location=global_device))
            logger.info(f"成功加载 {model_type} 模型")
        except Exception as e:
            logger.error(f"加载模型失败 {model_path}: {e}")

    def make_decision(self, state):
        """根据当前状态做出交易决策"""
        if not self.models:
            print("模型未初始化")
            return 0  # 默认持有

        if self.use_ensemble:
            # 集成PPO和SAC的决策
            ppo_action = self.models["ppo"].act(state)
            sac_action = self._continuous_to_discrete(self.models["sac"].act(state, deterministic=True))

            # 简单多数投票
            if ppo_action == sac_action:
                return ppo_action
            else:
                # 如果决策不一致，优先持有
                return 0
        else:
            # 使用单一模型决策 (默认PPO)
            return self.models["ppo"].act(state)

    def evaluate_strategy(self, episodes=100):
        """评估策略性能"""
        if not self.env or not self.models:
            print("环境或模型未初始化")
            return

        total_rewards = []
        win_rates = []
        max_drawdowns = []

        for _ in range(episodes):
            state = self.env.reset()
            episode_reward = 0

            while True:
                action = self.make_decision(state)
                state, reward, done = self.env.step(action)
                episode_reward += reward

                if done:
                    total_rewards.append(episode_reward)
                    win_rates.append(self.env.win_rate)
                    max_drawdowns.append(self.env.max_drawdown)
                    break

        avg_reward = np.mean(total_rewards)
        avg_win_rate = np.mean(win_rates)
        avg_max_drawdown = np.mean(max_drawdowns)

        print("策略评估结果:")
        print(f"平均奖励: {avg_reward:.2f}")
        print(f"平均胜率: {avg_win_rate:.2f}")
        print(f"平均最大回撤: {avg_max_drawdown:.2f}")

        return {"avg_reward": avg_reward, "avg_win_rate": avg_win_rate, "avg_max_drawdown": avg_max_drawdown}

    def self_improve(self, episodes=200):
        """模型自我提升"""
        print("开始模型自我提升...")
        # 先评估当前模型
        initial_performance = self.evaluate_strategy()
        print(f"初始性能: {initial_performance}")

        # 继续训练
        self.train_ppo(episodes=episodes)

        # 评估提升后的模型
        improved_performance = self.evaluate_strategy()
        print(f"提升后性能: {improved_performance}")

        # 计算提升幅度
        reward_improvement = (
            (improved_performance["avg_reward"] - initial_performance["avg_reward"])
            / initial_performance["avg_reward"]
            * 100
        )
        print(f"奖励提升幅度: {reward_improvement:.2f}%")

        return improved_performance
