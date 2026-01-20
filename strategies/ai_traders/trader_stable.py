import logging
import time
from datetime import timedelta
from typing import Any

import gymnasium as gym
import numpy as np
import pandas as pd
from gymnasium import spaces
from sklearn.preprocessing import StandardScaler
from stable_baselines3 import PPO
from stable_baselines3.common.evaluation import evaluate_policy

import talib as ta
from share.interfaces import ICacheManager, INewsFeatureProvider
from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.risk.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class TradingEnv(gym.Env):
    """交易环境类，用于模拟股票交易并提供强化学习所需的状态、动作和奖励
    支持A股T+1交易规则
    """

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        data: pd.DataFrame,
        window_size: int,
        initial_balance: float,
        trader_id: str,
        risk_manager: RiskManager | None = None,
        enable_fundamental: bool = False,
        fundamental_analyzer: Any | None = None,
        fundamental_weight: float = 0.15,
        enable_valuation_deviation: bool = False,
        valuation_deviation_detector: Any | None = None,
    ) -> None:
        super().__init__()

        # 处理多股票数据格式：检测是否为带前缀的列名格式
        self.data = self._process_multi_stock_data(data)
        self.window_size = window_size
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.shares_held = 0.0
        self.current_step = 0
        self.max_steps = len(self.data) - window_size - 1
        self.trader_id = trader_id
        self.purchase_dates: list[tuple[pd.Timestamp, float]] = []
        self.risk_manager = risk_manager or RiskManager()
        self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
        self.performance_history: list[float] = []
        self.action_space = spaces.Discrete(3)  # 0: Hold, 1: Buy, 2: Sell

        # 基本面分析支持（可选启用，确保向后兼容）
        self.enable_fundamental = enable_fundamental
        self.fundamental_analyzer = fundamental_analyzer
        # `data` 为 DataFrame 时，data.get("symbol") 会返回整列 Series，不能直接作为 symbol。
        # 这里仅用于基本面缓存 key/日志；训练域通常会禁用基本面。
        self.symbol = "000001.SZ"
        try:
            if isinstance(self.data, pd.DataFrame) and "symbol" in self.data.columns:
                s = self.data["symbol"].dropna()
                if not s.empty:
                    self.symbol = str(s.iloc[-1])
        except Exception:
            self.symbol = "000001.SZ"

        # 估值偏差分析支持（可选启用）
        self.enable_valuation_deviation = enable_valuation_deviation
        self.valuation_deviation_detector = valuation_deviation_detector
        if (
            self.enable_valuation_deviation
            and self.fundamental_analyzer
            and self.valuation_deviation_detector is None
        ):
            raise ValueError(
                "enable_valuation_deviation requires valuation_deviation_detector injected"
            )

        # 基本面权重配置（支持不同交易员类型使用不同权重）
        self.fundamental_weight = max(0.0, min(0.3, fundamental_weight))  # 限制权重范围[0.0, 0.3]

        # 基于交易员类型的默认权重调整
        if trader_id and "stable" in trader_id.lower():
            self.fundamental_weight = (
                fundamental_weight if fundamental_weight != 0.15 else 0.15
            )  # StableTrader默认0.15
        elif trader_id and "opportunistic" in trader_id.lower():
            self.fundamental_weight = (
                fundamental_weight if fundamental_weight != 0.15 else 0.05
            )  # OpportunisticTrader默认0.05
        elif trader_id and ("trend" in trader_id.lower() or "explorer" in trader_id.lower()):
            self.fundamental_weight = (
                fundamental_weight if fundamental_weight != 0.15 else 0.10
            )  # 其他交易员默认0.10

        # Define feature names（技术指标特征）
        self.technical_features = [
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

        # Ensure technical indicator columns exist for standard (non-prefixed) OHLCV inputs.
        # Upstream pipelines may already provide these columns; only compute when missing.
        indicator_cols = self.technical_features[5:]
        if any(col not in self.data.columns for col in indicator_cols):
            self.data = self._calculate_technical_indicators_for_env(self.data)

        # 基本面特征（可选）
        self.fundamental_features: list[str] = []
        if self.enable_fundamental and self.fundamental_analyzer:
            self.fundamental_features = [
                "pe_ratio",
                "pb_ratio",
                "ps_ratio",
                "fundamental_score",
            ]
            # 如果启用估值偏差分析，添加估值偏差评分特征
            if self.enable_valuation_deviation and self.valuation_deviation_detector:
                self.fundamental_features.append("valuation_deviation_score")

        # 合并所有特征
        self.feature_names = self.technical_features + self.fundamental_features

        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(len(self.feature_names),),
            dtype=np.float32,
        )

        self.scaler = StandardScaler()
        self._fit_scaler(self.data)
        self.last_action = 0

    def _process_multi_stock_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """处理多股票数据格式，将带前缀的列名转换为标准列名
        如果检测到多股票格式（如000001_open），则选择第一个股票作为主要交易标的
        """
        # 若已是标准 OHLCV 列，直接使用（避免把 pre_close 等下划线列误判为“多股票前缀列”）。
        required = {"open", "high", "low", "close", "volume"}
        if required.issubset(set(data.columns)):
            return data

        # 检测是否为多股票格式
        columns = data.columns.tolist()
        prefixed_columns = [
            col
            for col in columns
            if "_" in col
            and any(
                col.endswith(suffix)
                for suffix in [
                    "_open",
                    "_high",
                    "_low",
                    "_close",
                    "_volume",
                ]
            )
        ]

        if not prefixed_columns:
            # 标准格式，直接返回
            return data

        # 多股票格式，提取第一个股票的数据
        # 获取所有股票代码前缀
        prefixes = set()
        for col in prefixed_columns:
            if "_" in col:
                prefix = col.split("_")[0]
                prefixes.add(prefix)

        if not prefixes:
            return data

        # 选择第一个股票代码作为主要交易标的
        primary_stock = sorted(list(prefixes))[0]
        logger.info(f"检测到多股票数据格式，选择 {primary_stock} 作为主要交易标的")

        # 创建标准格式的数据
        standard_data = data.copy()

        # 基础OHLCV列映射
        basic_mappings = {
            "open": f"{primary_stock}_open",
            "high": f"{primary_stock}_high",
            "low": f"{primary_stock}_low",
            "close": f"{primary_stock}_close",
            "volume": f"{primary_stock}_volume",
        }

        # 添加基础列（强约束：不得为 OHLCV 造假；缺列必须 fail-fast）
        for standard_col, prefixed_col in basic_mappings.items():
            if prefixed_col in data.columns:
                standard_data[standard_col] = data[prefixed_col]
            else:
                raise ValueError(f"missing_required_column:{prefixed_col}")

        # 计算技术指标
        standard_data = self._calculate_technical_indicators_for_env(standard_data)
        return standard_data

    def _calculate_technical_indicators_for_env(self, df: pd.DataFrame) -> pd.DataFrame:
        """为环境数据计算技术指标"""
        try:
            close = df["close"].to_numpy(dtype=float)
            high = df["high"].to_numpy(dtype=float)
            low = df["low"].to_numpy(dtype=float)
            volume = df["volume"].to_numpy(dtype=float)

            # 移动平均线
            df["ma5"] = ta.SMA(close, timeperiod=5)
            df["ma10"] = ta.SMA(close, timeperiod=10)
            df["ma20"] = ta.SMA(close, timeperiod=20)
            df["ma60"] = ta.SMA(close, timeperiod=60)

            # MACD
            df["macd"], df["macdsignal"], df["macdhist"] = ta.MACD(close)

            # RSI
            df["rsi14"] = ta.RSI(close, timeperiod=14)

            # KDJ
            df["slowk"], df["slowd"] = ta.STOCH(high, low, close)
            df["fastj"] = 3 * df["slowk"] - 2 * df["slowd"]

            # 布林带
            df["upperband"], df["middleband"], df["lowerband"] = ta.BBANDS(close)

            # 成交量移动平均
            df["volume_ma5"] = ta.SMA(volume, timeperiod=5)
            df["volume_ma10"] = ta.SMA(volume, timeperiod=10)

            # 填充 NaN 值：用 bfill/ffill 明确表达（避免 pandas stubs 对 fillna(method=...) 的误判）
            df = df.bfill().ffill()

            return df

        except Exception as e:
            logger.error(f"技术指标计算失败: {e}")
            # 如果计算失败，为所有技术指标列填充默认值
            technical_cols = [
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
            for col in technical_cols:
                if col not in df.columns:
                    if "volume" in col:
                        df[col] = df.get("volume", 1000000)
                    else:
                        df[col] = df.get("close", 100.0)
            return df

    def _get_fundamental_features(self):
        """获取基本面特征向量（带缓存机制）"""
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return np.zeros(len(self.fundamental_features))

        # 检查缓存（5分钟有效期）
        current_time = time.time()
        cache_key = f"fundamental_{self.symbol}"

        if hasattr(self, "_fundamental_cache") and cache_key in self._fundamental_cache:
            cached_data, cache_time = self._fundamental_cache[cache_key]
            if current_time - cache_time < 300:  # 5分钟缓存
                return cached_data

        try:
            # 获取基本面数据
            fundamental_data = self.fundamental_analyzer.get_fundamental_data(self.symbol)
            if fundamental_data is not None and not fundamental_data.empty:
                # 获取估值指标
                valuation_result = self.fundamental_analyzer.analyze_valuation(self.symbol)
                fundamental_score_result = self.fundamental_analyzer.comprehensive_analysis(
                    self.symbol,
                )

                # 构建基本面特征向量
                pe_ratio = valuation_result.get("pe_ratio", 0.0) if valuation_result else 0.0
                pb_ratio = valuation_result.get("pb_ratio", 0.0) if valuation_result else 0.0
                ps_ratio = valuation_result.get("ps_ratio", 0.0) if valuation_result else 0.0
                fundamental_score = (
                    fundamental_score_result.get("overall_score", 0.0)
                    if fundamental_score_result
                    else 0.0
                )

                # 基础特征向量
                features = [pe_ratio, pb_ratio, ps_ratio, fundamental_score]

                # 如果启用估值偏差分析，添加估值偏差评分
                if self.enable_valuation_deviation and self.valuation_deviation_detector:
                    try:
                        # 获取估值数据，使用交易数据作为估值数据源
                        valuation_data = self.data.copy()
                        # 确保包含必要的估值列
                        if "pe_ratio" not in valuation_data.columns:
                            valuation_data["pe_ratio"] = pe_ratio
                        if "pb_ratio" not in valuation_data.columns:
                            valuation_data["pb_ratio"] = pb_ratio
                        if "ps_ratio" not in valuation_data.columns:
                            valuation_data["ps_ratio"] = ps_ratio

                        deviation_result = (
                            self.valuation_deviation_detector.detect_valuation_deviation(
                                symbol=self.symbol,
                                valuation_data=valuation_data,
                            )
                        )
                        valuation_deviation_score = (
                            deviation_result.get("deviation_score", 0.0)
                            if deviation_result
                            else 0.0
                        )
                        features.append(valuation_deviation_score)
                    except Exception as e:
                        # 如果估值偏差分析失败，使用默认值0.0
                        features.append(0.0)
                        logger.warning(f"估值偏差分析失败: {e}")

                features = np.array(features)
            else:
                # 如果获取失败，使用零向量
                features = np.zeros(len(self.fundamental_features))

            # 更新缓存
            if not hasattr(self, "_fundamental_cache"):
                self._fundamental_cache = {}
            self._fundamental_cache[cache_key] = (features, current_time)

            return features

        except Exception as e:
            logger.warning(f"获取基本面特征失败: {e}，使用零向量")
            return np.zeros(len(self.fundamental_features))

    def _fit_scaler(self, data: pd.DataFrame):
        """拟合特征标准化器（包含技术指标和基本面特征）"""
        # 获取技术指标特征
        technical_features = (
            data[self.technical_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
        )

        # 如果启用基本面分析，需要构建包含基本面特征的完整特征矩阵
        if (
            self.enable_fundamental
            and self.fundamental_analyzer
            and len(self.fundamental_features) > 0
        ):
            try:
                # 获取基本面特征（所有时间点使用相同的基本面数据）
                fundamental_row = self._get_fundamental_features()

                # 创建基本面特征DataFrame（所有行相同）
                fundamental_data_list = [fundamental_row.tolist()] * len(data)
                fundamental_df = pd.DataFrame(
                    fundamental_data_list,
                    columns=self.fundamental_features,
                    index=data.index,
                )

                # 合并技术指标和基本面特征
                all_features = pd.concat([technical_features, fundamental_df], axis=1)
                # 关键：避免 sklearn 的 “fitted with feature names” warning
                # - fit/transform 统一用 numpy array，避免 scaler 记录 feature_names_in_
                self.scaler.fit(np.asarray(all_features, dtype=float))

            except Exception as e:
                logger.error(f"基本面特征标准化器拟合失败: {e}，仅使用技术指标")
                # 如果基本面特征处理失败，回退到仅使用技术指标
                self.scaler.fit(np.asarray(technical_features, dtype=float))
        else:
            # 仅使用技术指标
            self.scaler.fit(np.asarray(technical_features, dtype=float))

    def _get_state(self):
        """获取当前状态（包含技术指标和基本面特征）"""
        start = self.current_step
        end = start + self.window_size
        window_data = self.data.iloc[start:end]

        # 获取技术指标特征
        technical_state = window_data[self.technical_features].iloc[-1].values

        # 获取基本面特征（如果启用）
        fundamental_state = self._get_fundamental_features()

        # 合并技术指标和基本面特征
        if len(fundamental_state) > 0:
            state = np.concatenate([technical_state, fundamental_state])
        else:
            state = technical_state

        # Ensure state is a 1D array with the correct number of features
        if state.ndim > 1:
            state = state.flatten()

        # Pad if necessary (should not happen with correct windowing)
        if len(state) < len(self.feature_names):
            padding = np.zeros(len(self.feature_names) - len(state))
            state = np.concatenate([state, padding])
        elif len(state) > len(self.feature_names):
            # Truncate if too long
            state = state[: len(self.feature_names)]

        # 强化学习对 NaN/inf 极其敏感：确保输入到 scaler 的 state 全部是有限数值
        state = np.nan_to_num(state, nan=0.0, posinf=0.0, neginf=0.0)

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
            position_ratio = (
                (self.shares_held * current_price) / portfolio_value if portfolio_value > 0 else 0
            )

            # 关键修复：buy_ratio 不能依赖不存在的 sector_boost，否则恒为 0 导致 RL 永远不买入。
            # 语义：每次 Buy 把仓位朝 max_position_size 推进一步（step），并使用可配置的步长。
            try:
                buy_step_ratio = float(self.risk_params.get("buy_step_ratio", 0.1) or 0.1)
            except Exception:
                buy_step_ratio = 0.1
            buy_step_ratio = float(max(0.0, min(1.0, buy_step_ratio)))

            remaining = float(max(0.0, float(max_position_size) - float(position_ratio)))
            buy_ratio = float(min(remaining, buy_step_ratio))
            if buy_ratio <= 0.0:
                logger.debug("风险控制: 已达最大仓位，无法买入")
                reward -= 0.1
            else:
                target_value_to_buy = float(portfolio_value) * float(buy_ratio)
                value_to_buy = float(min(self.balance, target_value_to_buy))
                if value_to_buy <= 0.0 or current_price <= 0:
                    reward -= 0.1
                else:
                    shares_to_buy = value_to_buy / current_price
                    self.balance -= shares_to_buy * current_price
                    self.shares_held += shares_to_buy
                    self.purchase_dates.append((current_date, shares_to_buy))
                    logger.debug(
                        f"买入: {shares_to_buy:.2f}股, 价格: {current_price:.2f}, "
                        f"余额: {self.balance:.2f}, 日期: {current_date}, "
                        f"buy_ratio: {buy_ratio:.3f}",
                    )

        elif action == 2 and self.shares_held > 0:  # Sell
            # 检查T+1规则
            earliest_purchase_date = (
                min(d[0] for d in self.purchase_dates) if self.purchase_dates else None
            )
            if earliest_purchase_date and (current_date - earliest_purchase_date).days >= 1:
                avg_purchase_price = (
                    sum(d[1] * self.data.loc[d[0]]["close"] for d in self.purchase_dates)
                    / self.shares_held
                )

                # Stop-loss/take-profit
                if current_price < avg_purchase_price * (
                    1 - self.risk_params.get("stop_loss_threshold", 0.05)
                ) or current_price > avg_purchase_price * (
                    1 + self.risk_params.get("take_profit_threshold", 0.1)
                ):
                    self.balance += self.shares_held * current_price
                    logger.debug(
                        f"卖出: {self.shares_held:.2f}股, 价格: {current_price:.2f}, "
                        f"余额: {self.balance:.2f}, 日期: {current_date}",
                    )
                    self.shares_held = 0
                    self.purchase_dates = []
                else:
                    logger.debug("风险控制: 未达到止损或止盈条件")
                    reward -= 0.1
            else:
                logger.debug(
                    f"T+1规则限制: 无法卖出，最早买入日期: {earliest_purchase_date}, "
                    f"当前日期: {current_date}",
                )
                reward -= 1

        # Update portfolio value and history
        portfolio_value = self.balance + self.shares_held * current_price
        self.performance_history.append(portfolio_value)

        # Calculate reward
        daily_return = (
            portfolio_value
            / (
                self.performance_history[-2]
                if len(self.performance_history) > 1
                else self.initial_balance
            )
        ) - 1

        # Risk-adjusted reward (simplified Sharpe)
        volatility = np.std(self.performance_history) if len(self.performance_history) > 1 else 0
        sharpe_ratio = daily_return / (volatility + 1e-6)
        reward += sharpe_ratio

        # 添加基本面因素到奖励函数（如果启用）
        if self.enable_fundamental and self.fundamental_analyzer:
            try:
                # 获取基本面评分
                fundamental_result = self.fundamental_analyzer.comprehensive_analysis(self.symbol)
                if fundamental_result:
                    fundamental_score = fundamental_result.get("overall_score", 0.0)
                    # 使用配置的基本面权重（支持不同交易员类型）
                    fundamental_weight = self.fundamental_weight

                    # 将基本面评分标准化到[-1, 1]范围
                    normalized_fundamental = (fundamental_score - 50) / 50  # 假设评分范围0-100

                    # 根据动作调整基本面奖励
                    if action == 1:  # 买入动作
                        # 基本面好时买入给予正奖励，基本面差时买入给予负奖励
                        fundamental_reward = normalized_fundamental * fundamental_weight
                    elif action == 2:  # 卖出动作
                        # 基本面差时卖出给予正奖励，基本面好时卖出给予负奖励
                        fundamental_reward = -normalized_fundamental * fundamental_weight
                    else:  # 持有动作
                        # 持有时基本面影响较小
                        fundamental_reward = 0.0

                    reward += fundamental_reward

                    # 记录基本面奖励（用于调试）
                    if abs(fundamental_reward) > 0.01:  # 只记录显著的基本面奖励
                        logger.debug(
                            f"基本面奖励: {fundamental_reward:.4f}, "
                            f"基本面评分: {fundamental_score:.2f}, 动作: {action}",
                        )

            except Exception as e:
                logger.warning(f"计算基本面奖励时出错: {e}")
                # 基本面计算失败不影响主要奖励

        # Update risk manager
        if self.current_step % 10 == 0:
            # self.risk_manager.learn_from_performance(
            #     self.trader_id, reward
            # )  # 方法不存在，暂时注释
            # risk_report = self.risk_manager.check_drawdown(
            #     self.trader_id, pd.Series(self.performance_history)
            # )  # 方法不存在，暂时注释
            # if risk_report.get("status") == "breached":
            #     logger.warning(
            #         f"风险控制: 超过最大回撤限制，当前回撤: {risk_report['drawdown']:.2%}"
            #     )
            #     reward -= 10  # Heavy penalty for breaching max drawdown
            pass  # 暂时跳过风险管理更新

        if done:
            self.balance += self.shares_held * current_price
            self.shares_held = 0
            logger.info(
                f"交易结束, 最终余额: {self.balance:.2f}, "
                f"收益率: {(self.balance / self.initial_balance - 1) * 100:.2f}%",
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
        sharpe_ratio = (
            returns.mean() / (returns.std() + 1e-6) * np.sqrt(252) if returns.std() > 0 else 0
        )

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


class _DictCacheManager(ICacheManager):
    """最小可用的内存缓存实现（仅用于训练域隔离）。"""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._hits = 0
        self._misses = 0

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._data:
            self._hits += 1
            return self._data[key]
        self._misses += 1
        return default

    def set(
        self, key: str, value: Any, ttl: int | timedelta | None = None
    ) -> bool:
        _ = ttl  # Dict cache ignores TTL; it is for training isolation only.
        self._data[key] = value
        return True

    def delete(self, key: str) -> bool:
        return self._data.pop(key, None) is not None

    def exists(self, key: str) -> bool:
        return key in self._data

    def clear(self, pattern: str | None = None) -> int:
        if pattern is None:
            count = len(self._data)
            self._data.clear()
            return count
        return self.clear_pattern(pattern)

    def get_many(self, keys: list[str]) -> dict[str, Any]:
        return {k: self.get(k) for k in keys}

    def set_many(self, mapping: dict[str, Any], ttl: int | timedelta | None = None) -> bool:
        _ = ttl
        for k, v in mapping.items():
            self._data[k] = v
        return True

    def delete_many(self, keys: list[str]) -> int:
        deleted = 0
        for k in keys:
            if self.delete(k):
                deleted += 1
        return deleted

    def get_ttl(self, key: str) -> int | None:
        if key not in self._data:
            return None
        return -1  # never expires

    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        _ = ttl
        return key in self._data

    def get_stats(self) -> dict[str, Any]:
        total = self._hits + self._misses
        hit_rate = (self._hits / total) if total > 0 else 0.0
        return {
            "hits": int(self._hits),
            "misses": int(self._misses),
            "hit_rate": float(hit_rate),
            "total_keys": int(len(self._data)),
            "memory_usage": 0,
            "evictions": 0,
        }

    def get_size(self) -> int:
        return int(len(self._data))

    def health_check(self) -> dict[str, Any]:
        return {"status": "healthy", "total_keys": int(len(self._data))}

    def clear_pattern(self, pattern: str) -> int:
        import fnmatch

        keys = [k for k in self._data.keys() if fnmatch.fnmatch(k, pattern)]
        for k in keys:
            self._data.pop(k, None)
        return int(len(keys))

    def get_keys(self) -> list[str]:
        return list(self._data.keys())

class StableTrader(BaseEnvTrader):
    """保守型AI交易员，优先考虑风险控制和资本保值。
    - 利用多种模型（PPO, SAC）进行训练，选择表现最稳健的模型。
    - 结合新闻和政策分析，避免在高风险时期进行交易。
    - 采用保守的止损策略，严格控制回撤。
    """

    def __init__(
        self,
        config: dict,
        *,
        news_feature_provider: INewsFeatureProvider | None = None,
        cache_manager: ICacheManager | None = None,
        data_loader: Any | None = None,
    ):
        """初始化保守型交易员。"""
        super().__init__(config)
        self.logger = logger
        self.cache_manager: ICacheManager = cache_manager or _DictCacheManager()
        self._data_loader = data_loader
        self.risk_manager = RiskManager()
        self.news_feature_provider = news_feature_provider
        self.enable_news_policy_features = bool(
            self.config.get("enable_news_policy_features", True)
        )
        if self.enable_news_policy_features and self.news_feature_provider is None:
            raise ValueError(
                "StableTrader requires news_feature_provider when "
                "enable_news_policy_features is True"
            )

        self.cache_dir = (self.config.get("cache", {}) or {}).get("dir", "cache")

        self.window_size = self.config.get("window_size", 30)
        self.total_timesteps = self.config.get("total_timesteps", 100000)
        self.improve_timesteps = self.config.get("improve_timesteps", 50000)
        self.risk_aversion = self.config.get("risk_aversion", 1.5)

        self.models: dict[str, PPO] = {}
        self.best_model: PPO | None = None
        self.env: TradingEnv | None = None
        self.is_trained = False
        self.stock_limit = 10

    # Alias for the production-facing contract used by trading_plan_generation_service.
    def generate_signals(self, ohlcv: pd.DataFrame) -> dict[str, Any]:
        return self.generate_trading_signals(ohlcv)

    def generate_trading_signals(self, data: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        """生成交易信号（生产可用：纯本地 OHLCV、确定性、A股 long-only）。

        说明：
        - 当前实现用于 Phase B3-2 的“团队式交易计划”主链路：StableTrader 必须能基于本地
          OHLCV 产生可解释、可回放的 buy/hold 决策。
        - 不引入 NEWS/POLICY（已按业务约束设为非必要项）。
        """
        _ = kwargs
        if data is None or getattr(data, "empty", True):
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "no_ohlcv"}

        if "close" not in data.columns:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "missing_close"}

        try:
            close = data["close"].astype(float)
        except Exception:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "close_cast_failed"}

        if len(close) < 30:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "insufficient_history"}

        # 简单稳定信号：偏向低波动、向上趋势。该规则必须保持确定性，供离线对照验证。
        ma_short = float(close.rolling(window=5).mean().iloc[-1])
        ma_long = float(close.rolling(window=20).mean().iloc[-1])
        last = float(close.iloc[-1])

        ret = close.pct_change().dropna()
        vol = float(ret.tail(20).std()) if len(ret) >= 20 else float(ret.std() or 0.0)
        vol = 0.0 if vol != vol else float(max(0.0, vol))  # NaN-safe

        trend_ok = bool(last > ma_long and ma_short > ma_long)
        low_vol = bool(vol <= 0.03)

        if not (trend_ok and low_vol):
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reasoning": f"filter_out(trend_ok={trend_ok},low_vol={low_vol},vol={vol:.4f})",
            }

        # 置信度：趋势强度越高、波动越低 -> 更高
        trend_strength = (ma_short / ma_long - 1.0) if ma_long > 0 else 0.0
        conf = float(min(1.0, max(0.0, trend_strength * 20.0 + (0.03 - vol) * 10.0)))

        # 仓位：稳定型保守配置
        pos = float(min(0.08, float(self.config.get("position_size", 0.08))))
        return {
            "action": "buy",
            "position": float(max(0.0, pos)),
            "confidence": float(conf),
            "expected_return": float(trend_strength),
            "risk_score": float(min(1.0, max(0.0, vol / 0.03))) if 0.03 > 0 else 0.5,
            "reasoning": f"trend_up_low_vol(trend_strength={trend_strength:.4f},vol={vol:.4f})",
        }

    def prepare_data(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
        """准备训练数据，包括获取、计算指标和集成分析，并进行缓存。"""
        stock_code = kwargs.get("stock_code") or kwargs.get("symbol")
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")
        if len(args) >= 3:
            stock_code = args[0]
            start_date = args[1]
            end_date = args[2]

        if (
            not isinstance(stock_code, str)
            or not isinstance(start_date, str)
            or not isinstance(end_date, str)
        ):
            raise ValueError("StableTrader.prepare_data requires stock_code/start_date/end_date")

        self.logger.info(f"为股票 {stock_code} 准备数据，时间范围: {start_date} 到 {end_date}")

        # 检查是否启用基本面分析来调整缓存键
        enable_fundamental = self.config.get("enable_fundamental", True)
        cache_suffix = "_with_fundamental" if enable_fundamental else "_no_fundamental"
        cache_key = f"stable_trader_data_{stock_code}_{start_date}_{end_date}{cache_suffix}"

        cached_df = self.cache_manager.get(cache_key)
        if cached_df is not None:
            self.logger.info(f"成功从缓存加载股票 {stock_code} 的数据。")
            return cached_df

        self.logger.info(f"缓存未命中，开始从 DataLoader 获取股票 {stock_code} 的数据。")
        if self._data_loader is None:
            raise ValueError("StableTrader.prepare_data requires injected data_loader (no random/mock OHLCV allowed)")

        df = None
        # Prefer common loader method names, but do not import zinfra here.
        if hasattr(self._data_loader, "load_stock_data"):
            try:
                df = self._data_loader.load_stock_data(stock_code, start_date, end_date)
            except TypeError:
                df = self._data_loader.load_stock_data(symbol=stock_code, start_date=start_date, end_date=end_date)
        elif hasattr(self._data_loader, "get_stock_data"):
            try:
                df = self._data_loader.get_stock_data(stock_code, start_date, end_date)
            except TypeError:
                df = self._data_loader.get_stock_data(symbol=stock_code, start_date=start_date, end_date=end_date)

        if df is None:
            raise ValueError("StableTrader.prepare_data data_loader returned None")

        if df.empty:
            self.logger.error(f"无法获取股票 {stock_code} 的数据。")
            raise ValueError(f"无法获取股票数据: {stock_code}")

        df = self._calculate_technical_indicators(df)
        df = self._integrate_news_policy_analysis(df, stock_code)

        # 集成基本面分析（如果启用）
        if enable_fundamental and self.fundamental_analyzer:
            df = self._integrate_fundamental_analysis(df, stock_code)
            self.logger.info(f"已为股票 {stock_code} 集成基本面分析特征")

        self.cache_manager.set(cache_key, df)
        self.logger.info(f"已将股票 {stock_code} 的处理后数据存入缓存。")
        return df

    def _calculate_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算技术指标。"""
        df_copy = df.copy()
        close = df_copy["close"].to_numpy(dtype=float)
        high = df_copy["high"].to_numpy(dtype=float)
        low = df_copy["low"].to_numpy(dtype=float)
        volume = df_copy["volume"].to_numpy(dtype=float)

        df_copy["ma5"] = ta.SMA(close, timeperiod=5)
        df_copy["ma10"] = ta.SMA(close, timeperiod=10)
        df_copy["ma20"] = ta.SMA(close, timeperiod=20)
        df_copy["ma60"] = ta.SMA(close, timeperiod=60)
        df_copy["macd"], df_copy["macdsignal"], df_copy["macdhist"] = ta.MACD(
            close,
            fastperiod=12,
            slowperiod=26,
            signalperiod=9,
        )
        df_copy["rsi14"] = ta.RSI(close, timeperiod=14)
        df_copy["slowk"], df_copy["slowd"] = ta.STOCH(
            high,
            low,
            close,
        )
        df_copy["upperband"], df_copy["middleband"], df_copy["lowerband"] = ta.BBANDS(close)
        df_copy["fastj"] = 3 * df_copy["slowk"] - 2 * df_copy["slowd"]
        df_copy["volume_ma5"] = ta.SMA(volume, timeperiod=5)
        df_copy["volume_ma10"] = ta.SMA(volume, timeperiod=10)
        return df_copy.dropna()

    def _integrate_news_policy_analysis(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """集成新闻和政策分析。"""
        df_copy = df.copy()
        df_copy["news_impact"] = 0.0
        df_copy["policy_impact"] = 0.0

        if not self.enable_news_policy_features:
            return df_copy

        provider = self.news_feature_provider
        if provider is None:
            raise RuntimeError("news_feature_provider is required but missing")

        try:
            start = df_copy.index.min().strftime("%Y-%m-%d")
            end = df_copy.index.max().strftime("%Y-%m-%d")
            impacts = provider.get_news_policy_impact(stock_code, start, end) or {}
        except Exception as e:
            self.logger.error(f"新闻/政策特征获取失败: {e}")
            return df_copy

        for date in df_copy.index:
            key = date.strftime("%Y-%m-%d")
            row = impacts.get(key) or {}
            df_copy.at[date, "news_impact"] = float(row.get("news_impact", 0.0) or 0.0)
            df_copy.at[date, "policy_impact"] = float(row.get("policy_impact", 0.0) or 0.0)
        return df_copy

    def _integrate_fundamental_analysis(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """Optionally enrich df with fundamental features."""
        enable_fundamental = bool(self.config.get("enable_fundamental", True))
        if not enable_fundamental or self.fundamental_analyzer is None:
            return df

        df_copy = df.copy()

        fundamental_features = [
            "pe_ratio",
            "pb_ratio",
            "ps_ratio",
            "roe",
            "roa",
            "debt_ratio",
            "current_ratio",
            "quick_ratio",
            "gross_margin",
            "net_margin",
            "revenue_growth",
            "profit_growth",
            "overall_score",
        ]

        for feature in fundamental_features:
            if feature not in df_copy.columns:
                df_copy[feature] = 0.0

        for date in df_copy.index:
            try:
                fundamental_data = self.fundamental_analyzer.comprehensive_analysis(
                    stock_code,
                    date.strftime("%Y-%m-%d"),
                )
                if not fundamental_data:
                    continue

                valuation = fundamental_data.get("valuation", {})
                df_copy.at[date, "pe_ratio"] = float(valuation.get("pe_ratio", 0.0) or 0.0)
                df_copy.at[date, "pb_ratio"] = float(valuation.get("pb_ratio", 0.0) or 0.0)
                df_copy.at[date, "ps_ratio"] = float(valuation.get("ps_ratio", 0.0) or 0.0)

                financial = fundamental_data.get("financial_health", {})
                df_copy.at[date, "roe"] = float(financial.get("roe", 0.0) or 0.0)
                df_copy.at[date, "roa"] = float(financial.get("roa", 0.0) or 0.0)
                df_copy.at[date, "debt_ratio"] = float(financial.get("debt_ratio", 0.0) or 0.0)
                df_copy.at[date, "current_ratio"] = float(
                    financial.get("current_ratio", 0.0) or 0.0
                )
                df_copy.at[date, "quick_ratio"] = float(financial.get("quick_ratio", 0.0) or 0.0)

                profitability = fundamental_data.get("profitability", {})
                df_copy.at[date, "gross_margin"] = float(
                    profitability.get("gross_margin", 0.0) or 0.0
                )
                df_copy.at[date, "net_margin"] = float(profitability.get("net_margin", 0.0) or 0.0)

                growth = fundamental_data.get("growth", {})
                df_copy.at[date, "revenue_growth"] = float(growth.get("revenue_growth", 0.0) or 0.0)
                df_copy.at[date, "profit_growth"] = float(growth.get("profit_growth", 0.0) or 0.0)

                df_copy.at[date, "overall_score"] = float(
                    fundamental_data.get("overall_score", 0.0) or 0.0
                )
            except Exception as exc:  # noqa: BLE001
                self.logger.warning(f"fundamental analyzer failed for {stock_code} @ {date}: {exc}")
                pos = int(df_copy.index.get_indexer(pd.Index([date]))[0])
                if pos > 0:
                    prev_date = df_copy.index.to_list()[pos - 1]
                    for feature in fundamental_features:
                        df_copy.at[date, feature] = df_copy.at[prev_date, feature]

        self.logger.info(
            f"fundamental features added for {stock_code}: {len(fundamental_features)}"
        )
        return df_copy

    def create_environment(self, data: pd.DataFrame, **kwargs: Any) -> Any:
        """根据提供的数据创建交易环境（支持基本面分析）。"""
        symbol = kwargs.get("symbol") or kwargs.get("stock_code")
        # 获取基本面分析配置
        enable_fundamental = self.config.get(
            "enable_fundamental",
            True,
        )  # StableTrader默认启用基本面
        fundamental_weight = self.config.get(
            "fundamental_weight",
            0.15,
        )  # StableTrader默认权重0.15

        # 创建交易环境，传入基本面分析支持
        env = TradingEnv(
            data=data,
            window_size=self.window_size,
            initial_balance=self.config.get("initial_balance", 1000000),
            trader_id=self.config.get("trader_id", "stable_trader_01"),
            risk_manager=self.risk_manager,
            enable_fundamental=enable_fundamental,
            fundamental_analyzer=self.fundamental_analyzer if enable_fundamental else None,
            fundamental_weight=fundamental_weight,
        )
        self.env = env

        if enable_fundamental and self.fundamental_analyzer:
            self.logger.info(f"交易环境创建成功（已启用基本面分析，股票代码: {symbol}）。")
        else:
            self.logger.info("交易环境创建成功（未启用基本面分析）。")

        return env

    def train_model(self, data: pd.DataFrame, **kwargs: Any) -> PPO | None:
        """训练模型，并选择最佳模型（针对基本面特征优化）。"""
        symbol = kwargs.get("symbol") or kwargs.get("stock_code")
        if self.env is None:
            self.create_environment(data, symbol=symbol)
        assert self.env is not None

        # 检查是否启用基本面分析来调整训练参数
        enable_fundamental = self.config.get("enable_fundamental", True)

        # 基于基本面特征调整训练参数
        if enable_fundamental:
            # 基本面特征需要更多训练步数来学习复杂模式
            base_timesteps = self.config.get("total_timesteps", 150000)  # 增加到15万步
            learning_rate = 3e-4  # 稍微降低学习率以更好学习基本面特征
            self.logger.info(
                f"启用基本面分析，使用增强训练参数: {base_timesteps} 步数, 学习率 {learning_rate}",
            )
        else:
            base_timesteps = self.config.get("total_timesteps", 100000)  # 标准10万步
            learning_rate = 3e-4
            self.logger.info(
                f"未启用基本面分析，使用标准训练参数: {base_timesteps} 步数",
            )

        self.logger.info("开始训练 PPO 模型...")
        ppo_model = PPO(
            "MlpPolicy",
            self.env,
            verbose=0,
            learning_rate=learning_rate,
            n_steps=2048,  # 保守型交易员使用较大的批次
            batch_size=64,
            n_epochs=10,
            gamma=0.99,  # 重视长期回报
            gae_lambda=0.95,
            clip_range=0.2,
            ent_coef=0.01,  # 适度探索
        )
        ppo_model.learn(total_timesteps=base_timesteps)
        self.models["ppo"] = ppo_model

        self.logger.info("开始训练第二个PPO模型作为备选...")
        ppo2_model = PPO(
            "MlpPolicy",
            self.env,
            verbose=0,
            learning_rate=learning_rate * 0.8,  # 稍微不同的学习率
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            gamma=0.99,
            gae_lambda=0.95,
            clip_range=0.2,
            ent_coef=0.005,  # 更保守的探索
        )
        ppo2_model.learn(total_timesteps=base_timesteps)
        self.models["ppo2"] = ppo2_model

        self.logger.info("评估模型以选择最佳模型...")
        # 增加评估轮数以更准确评估基本面模型
        eval_episodes = 10 if enable_fundamental else 5
        ppo_mean_reward, ppo_std_reward = evaluate_policy(
            self.models["ppo"],
            self.env,
            n_eval_episodes=eval_episodes,
            return_episode_rewards=False,
        )
        ppo2_mean_reward, ppo2_std_reward = evaluate_policy(
            self.models["ppo2"],
            self.env,
            n_eval_episodes=eval_episodes,
            return_episode_rewards=False,
        )

        self.logger.info(f"PPO 模型平均奖励: {ppo_mean_reward:.2f} ± {ppo_std_reward:.2f}")
        self.logger.info(f"PPO2 模型平均奖励: {ppo2_mean_reward:.2f} ± {ppo2_std_reward:.2f}")

        # 选择最佳模型，考虑稳定性（标准差）
        if ppo_mean_reward > ppo2_mean_reward or (
            abs(ppo_mean_reward - ppo2_mean_reward) < 0.01 and ppo_std_reward < ppo2_std_reward
        ):
            self.best_model = self.models["ppo"]
            self.model = self.best_model  # 同步到BaseEnvTrader的model属性
            self.logger.info("选择 PPO 作为最佳模型。")
        else:
            self.best_model = self.models["ppo2"]
            self.model = self.best_model  # 同步到BaseEnvTrader的model属性
            self.logger.info("选择 PPO2 作为最佳模型。")

        # 记录训练完成信息
        if enable_fundamental:
            self.logger.info(
                f"基本面增强的StableTrader训练完成，"
                f"最佳模型平均奖励: {max(ppo_mean_reward, ppo2_mean_reward):.2f}",
            )

        self.is_trained = True
        return self.best_model

    def predict_action(self, observation: np.ndarray) -> np.ndarray:
        """使用训练好的模型对 observation 预测动作。"""
        if not self.is_trained or self.model is None:
            self.logger.warning("模型尚未训练，无法进行决策。返回默认动作（持有）。")
            return np.array([0])

        action, _ = self.model.predict(observation, deterministic=True)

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

    # 注意：save_model 和 load_model 方法已迁移到 BaseEnvTrader
    # 使用统一的持久化接口，支持多种存储后端（文件系统、MongoDB等）
