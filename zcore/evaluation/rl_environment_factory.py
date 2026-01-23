"""RL环境工厂模块

提供标准化的强化学习环境创建和管理功能，
支持多种交易环境类型和配置参数。
"""

import logging
import os
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.rl_environment_contracts import RLEnvironmentConfig, RLEnvironmentType

logger = logging.getLogger(__name__)

# 检查gymnasium依赖
try:
    from gymnasium import spaces

    HAS_GYM_SUPPORT = True
except ImportError:
    HAS_GYM_SUPPORT = False
    logger.warning("gymnasium未安装，RL环境功能将受限")

# 检查stable_baselines3依赖
try:
    from stable_baselines3.common.vec_env import DummyVecEnv

    HAS_SB3_SUPPORT = True
except ImportError:
    HAS_SB3_SUPPORT = False
    logger.warning("stable_baselines3未安装，部分RL功能将受限")

# 延迟导入TradingEnv以避免循环依赖
HAS_TRADING_ENV = True  # 假设可用，在实际使用时再检查


class RLEnvironmentFactory:
    """RL环境工厂类

    负责创建和管理各种类型的强化学习环境，
    提供标准化的环境接口和配置管理。
    """

    def __init__(self):
        """初始化环境工厂"""
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self._env_cache = {}

        if not HAS_GYM_SUPPORT:
            self.logger.warning("缺少gymnasium依赖，环境创建功能将受限")

    @staticmethod
    def _allow_mock_data(config: RLEnvironmentConfig) -> bool:
        """Whether mock/synthetic RL env data is allowed.

        Default: False (fail-fast). Evidence/production paths must opt-in explicitly.
        """
        try:
            custom = getattr(config, "custom_params", None)
            if isinstance(custom, dict) and bool(custom.get("allow_mock_data")):
                return True
        except Exception:
            pass
        v = str(os.getenv("ZCORE_ALLOW_MOCK_RL_ENV", "")).strip().lower()
        return v in {"1", "true", "yes", "on"}

    def create_trading_env(self, config: RLEnvironmentConfig) -> Any:
        """创建标准化交易环境

        Args:
            config: RL环境配置

        Returns:
            创建的交易环境（可能是向量化的）

        """
        try:
            # 1. 数据准备
            if config.market_data.empty:
                if not self._allow_mock_data(config):
                    raise ValueError("market_data_empty (mock env disabled)")
                self.logger.warning("市场数据为空，将创建模拟环境（allow_mock_data=true）")

            # 2. 根据环境类型创建环境
            env = None
            if config.env_type == RLEnvironmentType.TRADING:
                env = self._create_basic_trading_env(config)
            elif config.env_type == RLEnvironmentType.PORTFOLIO:
                env = self._create_portfolio_env(config)
            elif config.env_type == RLEnvironmentType.MARKET_MAKING:
                env = self._create_market_making_env(config)
            elif config.env_type == RLEnvironmentType.ARBITRAGE:
                env = self._create_arbitrage_env(config)
            else:
                self.logger.warning(f"未知环境类型: {config.env_type}，使用基础交易环境")
                env = self._create_basic_trading_env(config)

            if env is None:
                if not self._allow_mock_data(config):
                    raise RuntimeError("rl_env_create_failed (mock env disabled)")
                self.logger.error("环境创建失败，返回模拟环境（allow_mock_data=true）")
                env = self._create_mock_trading_env(config)

            # 3. 环境包装与向量化
            if hasattr(config, "vectorize") and config.vectorize and HAS_SB3_SUPPORT:
                try:
                    env = DummyVecEnv([lambda: env])
                    self.logger.info("成功创建向量化环境")
                except Exception as e:
                    self.logger.warning(f"向量化失败: {e}，使用原始环境")

            # 4. 缓存环境（如果配置了缓存）
            if hasattr(config, "cache_key") and config.cache_key:
                self._env_cache[config.cache_key] = env

            return env

        except Exception as e:
            self.logger.error(f"创建交易环境失败: {e}")
            # Mock env must be explicit opt-in; otherwise fail-fast.
            if self._allow_mock_data(config):
                return self._create_mock_trading_env(config)
            raise

    def _create_basic_trading_env(self, config: RLEnvironmentConfig) -> Any | None:
        """创建基础交易环境

        Args:
            config: 环境配置

        Returns:
            交易环境实例

        """
        if config.market_data.empty:
            if not self._allow_mock_data(config):
                raise ValueError("market_data_empty (mock env disabled)")
            self.logger.warning("市场数据为空，创建模拟环境（allow_mock_data=true）")
            return self._create_mock_trading_env(config)

        # 尝试使用实际的TradingEnv
        if HAS_TRADING_ENV:
            try:
                # 延迟导入TradingEnv以避免循环依赖
                from strategies.ai_traders.trader_stable import TradingEnv

                # 准备市场数据
                market_data = self._prepare_market_data(config)

                # 创建实际的交易环境
                env = TradingEnv(
                    data=market_data,
                    window_size=config.lookback_window,
                    initial_balance=config.initial_capital,
                    trader_id=f"rl_trader_{id(config)}",
                    risk_manager=None,  # 可以后续扩展
                    enable_fundamental=False,  # 暂时禁用基本面分析
                    fundamental_analyzer=None,
                    fundamental_weight=0.0,
                    enable_valuation_deviation=False,
                )

                self.logger.info("成功创建实际TradingEnv环境")
                return env

            except Exception as e:
                # Mock env must be explicit opt-in; otherwise fail-fast so the issue is fixed at the source.
                if not self._allow_mock_data(config):
                    raise
                self.logger.warning(
                    f"创建实际TradingEnv失败: {e}，使用模拟环境（allow_mock_data=true）"
                )
                return self._create_mock_trading_env(config)
        else:
            # No TradingEnv implementation available. Fail-fast by default to avoid silent fake capability.
            if not self._allow_mock_data(config):
                raise RuntimeError("HAS_TRADING_ENV=false (mock env disabled)")
            self.logger.info("使用模拟交易环境（allow_mock_data=true）")
            return self._create_mock_trading_env(config)

    def _prepare_market_data(self, config: RLEnvironmentConfig) -> pd.DataFrame:
        """准备市场数据

        Args:
            config: 环境配置

        Returns:
            处理后的市场数据

        """
        market_data = config.market_data.copy()

        # 确保必要的列存在
        required_columns = ["open", "high", "low", "close", "volume"]
        missing_columns = [col for col in required_columns if col not in market_data.columns]

        if missing_columns:
            if not self._allow_mock_data(config):
                raise ValueError(
                    f"missing_required_columns:{missing_columns} (mock data disabled)"
                )
            self.logger.warning(
                f"缺少必要列: {missing_columns}，将使用模拟数据（allow_mock_data=true）"
            )
            # 创建模拟数据（training-only / tests-only）
            # 约束：避免随机数污染（即使是 mock env，也应可重复、可回滚、可定位）。
            n_rows = len(market_data) if not market_data.empty else 100
            base_price = 100.0
            linear_price = np.linspace(base_price, base_price + 1.0, n_rows)
            for col in missing_columns:
                if col == "volume":
                    market_data[col] = np.full(n_rows, 1000, dtype=int)
                else:
                    market_data[col] = linear_price

        # 添加技术指标（如果配置中指定了特征）
        if config.features:
            market_data = self._add_technical_indicators(market_data, config.features)

        return market_data

    def _add_technical_indicators(self, data: pd.DataFrame, features: list[str]) -> pd.DataFrame:
        """添加技术指标

        Args:
            data: 原始数据
            features: 需要的特征列表

        Returns:
            添加技术指标后的数据

        """
        result_data = data.copy()

        # 计算收益率
        if "returns" in features and "close" in data.columns:
            result_data["returns"] = data["close"].pct_change().fillna(0)

        # 计算波动率（简单版本）
        if "volatility" in features and "returns" in result_data.columns:
            result_data["volatility"] = result_data["returns"].rolling(window=20).std().fillna(0)

        # 计算RSI（简化版本）
        if "rsi" in features and "close" in data.columns:
            delta = data["close"].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            rs = gain / loss
            result_data["rsi"] = 100 - (100 / (1 + rs))
            result_data["rsi"] = result_data["rsi"].fillna(50)  # 默认中性值

        # 计算MACD（简化版本）
        if "macd" in features and "close" in data.columns:
            ema12 = data["close"].ewm(span=12).mean()
            ema26 = data["close"].ewm(span=26).mean()
            result_data["macd"] = ema12 - ema26
            result_data["macd"] = result_data["macd"].fillna(0)

        return result_data

    def _create_portfolio_env(self, config: RLEnvironmentConfig) -> Any | None:
        """创建投资组合环境"""
        self.logger.info("创建投资组合环境（待实现）")
        return self._create_mock_env(config)

    def _create_market_making_env(self, config: RLEnvironmentConfig) -> Any | None:
        """创建做市商环境"""
        self.logger.info("创建做市商环境（待实现）")
        return self._create_mock_env(config)

    def _create_arbitrage_env(self, config: RLEnvironmentConfig) -> Any | None:
        """创建套利环境"""
        self.logger.info("创建套利环境（待实现）")
        return self._create_mock_env(config)

    def _create_mock_trading_env(self, config: RLEnvironmentConfig) -> Any:
        """创建模拟交易环境

        Args:
            config: 环境配置

        Returns:
            模拟环境实例

        """
        return MockTradingEnv(config)

    def _create_mock_env(self, config: RLEnvironmentConfig) -> Any:
        """创建通用模拟环境"""
        return MockTradingEnv(config)

    def _get_default_features(self) -> list[str]:
        """获取默认特征列表"""
        return [
            "open",
            "high",
            "low",
            "close",
            "volume",
            "returns",
            "volatility",
            "rsi",
            "macd",
        ]

    def validate_config(self, config: RLEnvironmentConfig) -> dict[str, Any]:
        """验证环境配置

        Args:
            config: 环境配置

        Returns:
            验证结果

        """
        validation_result = {
            "valid": True,
            "errors": [],
            "warnings": [],
        }

        # 检查市场数据
        if config.market_data.empty:
            validation_result["warnings"].append("市场数据为空")

        # 检查特征列
        if config.features:
            missing_features = [f for f in config.features if f not in config.market_data.columns]
            if missing_features:
                validation_result["errors"].append(
                    f"缺少特征列: {missing_features}",
                )
                validation_result["valid"] = False

        # 检查数据长度
        if len(config.market_data) < config.lookback_window:
            validation_result["errors"].append(
                f"数据长度({len(config.market_data)})小于历史窗口({config.lookback_window})",
            )
            validation_result["valid"] = False

        return validation_result


class MockTradingEnv:
    """模拟交易环境

    用于在缺少实际环境实现时提供基础功能，
    主要用于测试和开发阶段。
    """

    def __init__(self, config: RLEnvironmentConfig):
        """初始化模拟环境"""
        self.config = config
        self.current_step = 0
        self.max_steps = len(config.market_data) if not config.market_data.empty else 100

        # 定义观察空间和动作空间
        if HAS_GYM_SUPPORT:
            self.observation_space = spaces.Box(
                low=-np.inf,
                high=np.inf,
                shape=(config.lookback_window * 5,),
                dtype=np.float32,
            )

            if config.action_space_type == "discrete":
                self.action_space = spaces.Discrete(3)  # 买入、卖出、持有
            else:
                self.action_space = spaces.Box(
                    low=-1,
                    high=1,
                    shape=(1,),
                    dtype=np.float32,
                )
        else:
            # 当gym不可用时，设置默认的观察空间和动作空间属性为None
            self.observation_space = None
            self.action_space = None

        self.logger = logging.getLogger(f"{__name__}.MockTradingEnv")
        self.logger.info("模拟交易环境初始化完成")

    def reset(self):
        """重置环境"""
        self.current_step = 0
        state = np.zeros(self.config.lookback_window * 5, dtype=np.float32)
        info = {}
        return state, info

    def step(self, action):
        """执行动作"""
        self.current_step += 1

        # 模拟状态转换
        next_state = np.zeros(self.config.lookback_window * 5, dtype=np.float32)
        next_state[0] = float(self.current_step)

        # 模拟奖励
        reward = 0.0

        # 检查是否结束
        terminated = self.current_step >= self.max_steps
        truncated = False

        info = {
            "step": self.current_step,
            "portfolio_value": float(getattr(self.config, "initial_capital", 100000.0)),
        }

        return next_state, reward, terminated, truncated, info

    def render(self, mode="human"):
        """渲染环境"""
        if self.config.render:
            self.logger.info(f"Step: {self.current_step}/{self.max_steps}")

    def close(self):
        """关闭环境"""
