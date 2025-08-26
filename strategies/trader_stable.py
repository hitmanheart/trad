from typing import ClassVar, Dict, List, Optional, Tuple
from datetime import datetime

import gymnasium as gym
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import talib as ta
import torch
import torch.nn as nn
import torch.optim as optim

from gymnasium import spaces
from sklearn.preprocessing import StandardScaler
from stable_baselines3 import PPO, SAC
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.evaluation import evaluate_policy

from data.data_cache import DataCache
from data.data_loader import DataLoader
from strategies.risk.risk_manager import RiskManager
from utils.log_config import get_logger
from core.governance.version_control import get_git_commit_hash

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
        self.performance_history.append(performance)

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


class CLSTPPO(PPO):
    """
    改进版PPO模型，增加了因果语言结构转换(CLST)机制
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 添加CLST层
        self.clst_layer = nn.Sequential(
            nn.Linear(self.policy.features_extractor.features_dim, 128),
            nn.ReLU(),
            nn.Linear(128, self.policy.features_extractor.features_dim),
        )
        self.clst_optimizer = optim.Adam(self.clst_layer.parameters(), lr=1e-4)

    def train(self, *args, **kwargs):
        # 标准PPO训练
        super().train(*args, **kwargs)
        # CLST层训练
        self.clst_optimizer.zero_grad()

        # 获取策略网络的特征输出
        if hasattr(self.policy, "features_extractor"):
            # 随机采样一批数据用于CLST训练
            batch_size = 32
            obs_shape = self.observation_space.shape
            random_obs = torch.randn(batch_size, *obs_shape, device=self.device)

            # 获取特征提取器的输出
            features = self.policy.features_extractor(random_obs)

            # 通过CLST层转换
            transformed_features = self.clst_layer(features)

            # 计算CLST损失：鼓励转换后的特征与原始特征保持相似性
            clst_loss = nn.MSELoss()(transformed_features, features)

            # 反向传播和优化
            clst_loss.backward()
            self.clst_optimizer.step()


class ConservativeTrader:
    """
    稳健型交易员类，基于强化学习(CLST-PPO和SAC)实现稳定复利策略
    """

    def __init__(self, config: Dict):
        self.config = config
        self.risk_params = config.get(
            "risk_params", {"max_drawdown": 0.1, "max_position": 0.2, "stop_loss": 0.05, "take_profit": 0.1}
        )
        self.models = {"clst_ppo": None, "sac": None}
        self.best_model = None
        self.env = None
        self.is_trained = False
        # 初始化数据缓存（统一配置）
        from config.config_manager import get_config

        unified_config = get_config()
        self.data_cache = DataCache(config=unified_config)
        # 设置单个交易员关注的股票数量
        self.stock_limit = 10
        # 初始化新闻政策分析官
        from .news_policy_analyzer import NewsPolicyAnalyzer

        self.news_analyzer = NewsPolicyAnalyzer()

    def backup_best_model(self, backup_path: str):
        """
        备份最佳模型到指定路径
        Args:
            backup_path: 备份文件路径
        """
        if self.best_model:
            import os
            import shutil

            # 确保备份目录存在
            os.makedirs(os.path.dirname(backup_path), exist_ok=True)
            # 假设best_model是一个文件路径
            if isinstance(self.best_model, str) and os.path.exists(self.best_model):
                shutil.copy2(self.best_model, backup_path)
                logger.info(f"最佳模型已备份到: {backup_path}")
            else:
                # 如果best_model是模型对象而不是路径
                self.best_model.save(backup_path)
                logger.info(f"最佳模型已保存到: {backup_path}")
        else:
            logger.warning("没有可备份的最佳模型，请先训练或加载模型")

    def prepare_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        准备训练数据，优先从缓存获取
        """
        logger.info(f"获取股票数据: {stock_code}, 起始日期: {start_date}, 结束日期: {end_date}")

        # 尝试从缓存获取数据
        adjust = "qfq"
        cached_df = self.data_cache.get_cached_data("stock", stock_code, start_date, end_date, adjust)
        if cached_df is not None:
            logger.info(f"从缓存获取股票 {stock_code} 数据成功")
            return cached_df

        # 缓存未命中，使用 DataLoader 获取数据
        logger.info(f"缓存未命中，使用 DataLoader 获取股票 {stock_code} 数据")
        dl = DataLoader()
        df = dl.get_stock_data(stock_code, start_date, end_date)

        # 确保数据不为空
        if df is None or df.empty:
            raise ValueError(f"无法获取股票数据: {stock_code}")

        # DataLoader 已返回标准列并以date为索引，这里仅选择需要列
        required_columns = ["open", "high", "low", "close", "volume"]
        available_columns = [col for col in required_columns if col in df.columns]
        if not available_columns:
            raise ValueError(f"没有找到需要的列: {required_columns}")
        df = df[available_columns].dropna()

        # 计算技术指标
        df = self._calculate_technical_indicators(df)
        logger.info(f"计算技术指标后，数据形状: {df.shape}，列名: {df.columns.tolist()}")

        # 集成新闻政策分析
        df = self._integrate_news_policy_analysis(df)
        logger.info(f"集成新闻政策分析后，数据形状: {df.shape}")

        # 保存到缓存
        self.data_cache.save_data_to_cache("stock", stock_code, start_date, end_date, adjust, df)
        logger.info(f"股票 {stock_code} 数据已保存到缓存")
        return df

    def _calculate_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        计算常用技术指标并添加到数据中
        """
        # 复制原始数据以避免修改
        df_copy = df.copy()

        # 移动平均线
        df_copy["ma5"] = ta.SMA(df_copy["close"], timeperiod=5)
        df_copy["ma10"] = ta.SMA(df_copy["close"], timeperiod=10)
        df_copy["ma20"] = ta.SMA(df_copy["close"], timeperiod=20)
        df_copy["ma60"] = ta.SMA(df_copy["close"], timeperiod=60)

        # MACD
        df_copy["macd"], df_copy["macdsignal"], df_copy["macdhist"] = ta.MACD(
            df_copy["close"], fastperiod=12, slowperiod=26, signalperiod=9
        )

        # RSI
        df_copy["rsi14"] = ta.RSI(df_copy["close"], timeperiod=14)

        # KDJ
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

        # Bollinger Bands
        df_copy["upperband"], df_copy["middleband"], df_copy["lowerband"] = ta.BBANDS(
            df_copy["close"], timeperiod=20, nbdevup=2, nbdevdn=2, matype=0
        )

        # 成交量相关指标
        df_copy["volume_ma5"] = ta.SMA(df_copy["volume"], timeperiod=5)
        df_copy["volume_ma10"] = ta.SMA(df_copy["volume"], timeperiod=10)

        # 处理计算指标后产生的NaN值
        df_copy = df_copy.dropna()

        return df_copy

    def create_environment(self, data: pd.DataFrame) -> TradingEnv:
        """
        创建交易环境
        """
        self.env = TradingEnv(
            data,
            window_size=self.config.get("window_size", 30),
            initial_balance=self.config.get("initial_balance", 100000),
            risk_params=self.risk_params,
        )
        return self.env

    def train_models(self, data: pd.DataFrame) -> Tuple[CLSTPPO, SAC]:
        """
        训练CLST-PPO和SAC模型
        """
        if self.env is None:
            self.create_environment(data)

        # 训练CLST-PPO模型
        logger.info("开始训练CLST-PPO模型...")
        # 创建checkpoint回调
        checkpoint_callback_ppo = CheckpointCallback(
            save_freq=10000,
            save_path="./models/ppo_checkpoints/",
            name_prefix="clst_ppo",
            save_replay_buffer=True,
            save_vecnormalize=True,
        )
        self.models["clst_ppo"] = CLSTPPO(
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
        self.models["clst_ppo"].learn(
            total_timesteps=self.config.get("total_timesteps", 100000), callback=checkpoint_callback_ppo
        )

        # 由于DiscreteSAC导入问题，暂时使用PPO模型替代
        logger.info("开始训练第二个PPO模型作为替代...")
        # 创建checkpoint回调
        checkpoint_callback_ppo2 = CheckpointCallback(
            save_freq=10000,
            save_path="./models/ppo2_checkpoints/",
            name_prefix="ppo2",
            save_replay_buffer=True,
            save_vecnormalize=True,
        )
        self.models["sac"] = PPO(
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
        self.models["sac"].learn(
            total_timesteps=self.config.get("total_timesteps", 100000), callback=checkpoint_callback_ppo2
        )

        self.is_trained = True
        # 选择表现更好的模型
        self.select_best_model()
        return self.models["clst_ppo"], self.models["sac"]

    def select_best_model(self) -> None:
        """
        评估并选择表现最好的模型
        """
        if not self.is_trained:
            logger.warning("模型尚未训练，无法选择最佳模型")
            return

        # 评估CLST-PPO
        ppo_mean_reward, _ = evaluate_policy(self.models["clst_ppo"], self.env, n_eval_episodes=5)
        logger.info(f"CLST-PPO平均奖励: {ppo_mean_reward:.2f}")

        # 检查SAC模型是否存在
        if self.models["sac"] is not None:
            # 评估SAC
            sac_mean_reward, _ = evaluate_policy(self.models["sac"], self.env, n_eval_episodes=5)
            logger.info(f"SAC平均奖励: {sac_mean_reward:.2f}")

            if ppo_mean_reward > sac_mean_reward:
                self.best_model = self.models["clst_ppo"]
                logger.info("选择CLST-PPO作为最佳模型")
            else:
                self.best_model = self.models["sac"]
                logger.info("选择SAC作为最佳模型")
        else:
            # 只有CLST-PPO模型可用
            self.best_model = self.models["clst_ppo"]
            logger.info("SAC模型不可用，选择CLST-PPO作为最佳模型")

    def _integrate_news_policy_analysis(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        集成新闻政策分析结果到数据中
        """
        # 确保新闻和政策缓存已更新
        self.news_analyzer.update_news_cache()
        self.news_analyzer.update_policy_cache()

        # 为数据添加新闻政策相关特征
        df_copy = df.copy()
        df_copy["news_impact"] = 0.0
        df_copy["policy_impact"] = 0.0

        for date in df_copy.index:
            # 转换为datetime.date类型
            try:
                current_date = pd.to_datetime(date).date()
                # 获取新闻影响
                news_impacts = self.news_analyzer.get_news_impact_on_date(current_date)
                if news_impacts:
                    # 计算平均新闻影响得分
                    avg_news_impact = sum(
                        impact["impact_score"] * (1 if impact["sentiment"] > 0 else -1) for impact in news_impacts
                    ) / len(news_impacts)
                    df_copy.at[date, "news_impact"] = avg_news_impact

                # 获取政策影响 (假设股票属于科技行业)
                policy_impact = self.news_analyzer.get_policy_impact_on_sector("科技", current_date)
                df_copy.at[date, "policy_impact"] = policy_impact
            except Exception as e:
                logger.error(f"处理日期 {date} 的新闻政策分析时出错: {e}")
                continue

        return df_copy

    def make_decision(self, state: np.ndarray) -> int:
        """
        基于当前状态做出交易决策
        """
        if self.best_model is None:
            logger.warning("没有可用模型，返回默认决策: 持有")
            return 0

        # 获取当前日期（假设state是按照时间顺序排列的，最后一个状态是当前日期）
        # 注意：这里需要根据实际情况调整获取当前日期的方式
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
        action, _ = self.best_model.predict(state, deterministic=True)
        action = int(action)

        # 如果有强烈的正面新闻影响，考虑增加买入概率
        if news_impact_score > 0.5 and action != 1:
            logger.info(f"强烈正面新闻影响 ({news_impact_score}), 调整决策为买入")
            action = 1
        # 如果有强烈的负面新闻影响，考虑增加卖出概率
        elif news_impact_score < -0.5 and action != 2:
            logger.info(f"强烈负面新闻影响 ({news_impact_score}), 调整决策为卖出")
            action = 2

        # 如果有强烈的正面政策影响，考虑增加买入概率
        if policy_impact > 0.7 and action != 1:
            logger.info(f"强烈正面政策影响 ({policy_impact}), 调整决策为买入")
            action = 1
        # 如果有强烈的负面政策影响，考虑增加卖出概率
        elif policy_impact < -0.7 and action != 2:
            logger.info(f"强烈负面政策影响 ({policy_impact}), 调整决策为卖出")
            action = 2

        return action

    def update_parameters(self, params: Dict) -> None:
        """
        更新策略参数
        """
        if "risk_params" in params:
            self.risk_params.update(params["risk_params"])
            logger.info(f"更新风险参数: {self.risk_params}")
        if "config" in params:
            self.config.update(params["config"])
            logger.info(f"更新配置参数: {self.config}")
        # 如果环境已存在，更新环境的风险参数
        if self.env is not None:
            self.env.risk_params.update(self.risk_params)
            self.env.risk_manager = RiskManager(
                max_drawdown=self.risk_params.get("max_drawdown", 0.1),
                max_position=self.risk_params.get("max_position", 0.2),
                stop_loss=self.risk_params.get("stop_loss", 0.05),
                take_profit=self.risk_params.get("take_profit", 0.1),
            )
            logger.info("已更新环境风险参数")

    def self_improve(self, new_data: pd.DataFrame) -> None:
        """
        使用新数据进行自我提升
        """
        logger.info("开始自我提升...")
        # 创建新环境
        new_env = TradingEnv(
            new_data,
            window_size=self.config.get("window_size", 30),
            initial_balance=self.config.get("initial_balance", 100000),
            risk_params=self.risk_params,
        )
        # 继续训练最佳模型
        if self.best_model is not None:
            self.best_model.set_env(new_env)
            self.best_model.learn(total_timesteps=self.config.get("improve_timesteps", 50000))
            logger.info("自我提升完成")
        else:
            logger.warning("没有可用模型进行自我提升")

    def save_model(self, path: str) -> None:
        """
        保存最佳模型和参数
        """
        if self.best_model is not None:
            self.best_model.save(path)
            # 保存参数
            import json

            params_to_save = {
                "risk_params": self.risk_params,
                "config": self.config,
                "_metadata": {
                    "saved_at": datetime.now().isoformat(),
                    "git_commit_hash": get_git_commit_hash(),
                }
            }

            with open(f"{path}_params.json", "w") as f:
                json.dump(params_to_save, f, indent=4)
            logger.info(f"模型和参数已保存至: {path}")
        else:
            logger.warning("没有可用模型进行保存")

    def load_model(self, model_name: str, path: str):
        """
        从文件加载模型
        """
        import json
        import os

        if model_name == "clst_ppo":
            self.models["clst_ppo"] = CLSTPPO.load(path)
        elif model_name == "sac":
            self.models["sac"] = SAC.load(path)
        else:
            raise ValueError(f"不支持的模型类型: {model_name}")
        logger.info(f"已加载模型: {model_name} 从 {path}")

        params_path = f"{path}_params.json"
        if os.path.exists(params_path):
            with open(params_path, "r") as f:
                params = json.load(f)
                self.risk_params = params.get("risk_params", self.risk_params)
                self.config = params.get("config", self.config)

                # 版本校验
                metadata = params.get("_metadata", {})
                saved_hash = metadata.get("git_commit_hash")
                current_hash = get_git_commit_hash()
                if saved_hash and saved_hash != current_hash:
                    logger.warning(
                        f"模型版本不匹配! 模型是在 {saved_hash} 版本下保存的, 而当前代码是 {current_hash} 版本。可能存在兼容性问题。"
                    )

            logger.info(f"模型和参数已从以下路径加载: {path}")

    def evaluate_model_performance(self, model_name: str, env: TradingEnv, n_eval_episodes: int = 5) -> Dict:
        """
        评估模型性能并返回关键指标
        """
        model = self.models.get(model_name)
        if not model:
            raise ValueError(f"模型 {model_name} 未加载")

        # 评估模型
        mean_reward, std_reward = evaluate_policy(model, env, n_eval_episodes=n_eval_episodes)

        # 收集额外的性能指标
        portfolio_values = []
        for _ in range(n_eval_episodes):
            obs, _ = env.reset()
            portfolio_value = env.initial_balance
            portfolio_values.append(portfolio_value)
            terminated = False
            while not terminated:
                action, _ = model.predict(obs, deterministic=True)
                obs, _, terminated, _, info = env.step(action)
                portfolio_values.append(info["portfolio_value"])

        # 计算性能指标
        returns = np.diff(portfolio_values) / portfolio_values[:-1]
        total_return = (portfolio_values[-1] / portfolio_values[0] - 1) * 100
        sharpe_ratio = np.mean(returns) / (np.std(returns) + 1e-8) * np.sqrt(252)

        # 计算最大回撤
        rolling_max = np.maximum.accumulate(portfolio_values)
        drawdown = (portfolio_values - rolling_max) / rolling_max
        max_drawdown = np.min(drawdown) * 100

        performance_metrics = {
            "mean_reward": mean_reward,
            "std_reward": std_reward,
            "total_return(%)": total_return,
            "sharpe_ratio": sharpe_ratio,
            "max_drawdown(%)": max_drawdown,
        }

        logger.info(f"模型 {model_name} 评估结果: {performance_metrics}")
        return performance_metrics

    def visualize_performance(self, portfolio_values: List[float], metrics: Dict, save_path: Optional[str] = None):
        """
        可视化投资组合表现和关键指标
        """
        plt.figure(figsize=(12, 8))

        # 绘制投资组合价值曲线
        plt.subplot(2, 1, 1)
        plt.plot(portfolio_values)
        plt.title("投资组合价值走势")
        plt.xlabel("步骤")
        plt.ylabel("价值")

        # 绘制最大回撤
        rolling_max = np.maximum.accumulate(portfolio_values)
        drawdown = (portfolio_values - rolling_max) / rolling_max
        plt.subplot(2, 1, 2)
        plt.plot(drawdown, color="red")
        plt.title("最大回撤")
        plt.xlabel("步骤")
        plt.ylabel("回撤比例")

        plt.tight_layout()

        # 添加指标文本
        metrics_text = "\n".join([f"{k}: {v:.2f}" for k, v in metrics.items()])
        plt.figtext(0.02, 0.02, metrics_text, fontsize=10)

        if save_path:
            plt.savefig(save_path)
            logger.info(f"性能可视化已保存至 {save_path}")
        else:
            plt.show()


if __name__ == "__main__":
    # 测试代码
    config = {"window_size": 30, "total_timesteps": 100000, "improve_timesteps": 50000}

    # 创建交易员实例
    trader = ConservativeTrader(config)

    # 准备数据 (使用贵州茅台作为示例)
    data = trader.prepare_data("600519", "2018-01-01", "2023-12-31")
    print(f"数据形状: {data.shape}")
    print(data.head())

    # 训练模型
    ppo_model, sac_model = trader.train_models(data)

    # 评估模型
    model_name = "clst_ppo" if trader.best_model == trader.models["clst_ppo"] else "sac"
    metrics = trader.evaluate_model_performance(model_name, trader.env, n_eval_episodes=10)
    print(f"模型 {model_name} 评估结果: {metrics}")

    # 可视化性能
    portfolio_values = []
    obs, _ = trader.env.reset()
    portfolio_values.append(trader.env.initial_balance)
    terminated = False
    while not terminated:
        action, _ = trader.best_model.predict(obs, deterministic=True)
        obs, _, terminated, _, info = trader.env.step(action)
        portfolio_values.append(info["portfolio_value"])
    trader.visualize_performance(portfolio_values, metrics, "performance_visualization.png")

    # 保存模型
    trader.save_model("conservative_trader_best_model")

    # 使用新数据进行自我提升 (使用2024年数据)
    new_data = trader.prepare_data("600519", "2024-01-01", "2024-06-30")
    trader.self_improve(new_data)

    # 再次评估
    mean_reward_after, std_reward_after = evaluate_policy(trader.best_model, TradingEnv(new_data), n_eval_episodes=5)
    print(f"自我提升后平均奖励: {mean_reward_after:.2f} +/- {std_reward_after:.2f}")
