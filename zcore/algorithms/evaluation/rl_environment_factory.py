"""RL 环境工厂模块

提供标准化的强化学习环境创建功能
支持多种交易类型和配置参数
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

# 可选依赖检查
HAS_GYM_SUPPORT = False
try:
    HAS_GYM_SUPPORT = True
except ImportError:
    HAS_GYM_SUPPORT = False
    logger.warning("gym未安装,RL环境功能将受限")

# Stable Baselines3 支持检查
HAS_SB3_SUPPORT = False
try:
    HAS_SB3_SUPPORT = True
except ImportError:
    HAS_SB3_SUPPORT = False
    logger.warning("stable_baselines3 未安装,RL功能将受限")

# TradingEnv 支持检查
HAS_TRADING_ENV = False
try:
    HAS_TRADING_ENV = True
except ImportError:
    HAS_TRADING_ENV = False
    logger.warning("无法导入TradingEnv 将使用模拟环境")


class RLEnvironmentFactory:
    """RL 环境工厂

    负责创建各种类型的强化学习环境
    提供标准化的接口和配置
    """

    def __init__(self):
        """初始化环境工厂"""
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self._env_cache = {}
        if not HAS_GYM_SUPPORT:
            self.logger.warning("缺少gym依赖 环境创建功能将受限")

    def _create_instance(self, env_type: str, config: Any, **kwargs) -> Any:
        """创建实例的核心方法

        Args:
            env_type: 环境类型
            config: 配置
            **kwargs: 额外参数

        Returns:
            创建的环境实例

        """
        try:
            # 1. 验证数据
            # 安全访问config的market_data属性
            market_data = getattr(config, "market_data", None)
            if market_data is None or (hasattr(market_data, "empty") and market_data.empty):
                self.logger.warning("市场数据为空 将创建模拟环境")

            # 2. 根据类型创建环境
            env = None
            # 安全访问config的env_type和value属性
            env_type_value = (
                getattr(getattr(config, "env_type", None), "value", env_type)
                if hasattr(config, "env_type")
                else env_type
            )
            if env_type_value == "TRADING":  # 使用字符串代替枚举
                env = self._create_basic_trading_env(config)
            elif env_type_value == "PORTFOLIO":
                env = self._create_portfolio_env(config)
            elif env_type_value == "MARKET_MAKING":
                env = self._create_market_making_env(config)
            elif env_type_value == "ARBITRAGE":
                env = self._create_arbitrage_env(config)
            else:
                self.logger.warning(f"未知类型: {env_type_value} 将使用基础交易环境")
                env = self._create_basic_trading_env(config)

            if env is None:
                self.logger.error("创建失败 返回空环境")
                env = self._create_mock_trading_env(config)

            # 3. 向量化处理
            vectorize_attr = getattr(config, "vectorize", False)
            if vectorize_attr and HAS_SB3_SUPPORT:
                try:
                    # 安全访问DummyVecEnv
                    dummy_vec_env = globals().get("DummyVecEnv")
                    if dummy_vec_env:
                        env = dummy_vec_env([lambda: env])
                        self.logger.info("成功创建向量化环境")
                except Exception as e:
                    self.logger.warning(f"向量化失败 {e} 将使用原始环境")

            # 4. 缓存处理(如果配置了缓存)
            cache_key_attr = getattr(config, "cache_key", None)
            if cache_key_attr:
                self._env_cache[cache_key_attr] = env

            return env
        except Exception as e:
            self.logger.error(f"创建交易环境失败: {e}")
            # 返回模拟环境作为备选
            return self._create_mock_trading_env(config)

    def create_trading_env(self, config: Any) -> Any:
        """创建标准交易环境

        Args:
            config: RL 配置

        Returns:
            创建的交易环境实例

        """
        # 安全访问config的env_type和value属性
        env_type_value = (
            getattr(getattr(config, "env_type", None), "value", "TRADING")
            if hasattr(config, "env_type")
            else "TRADING"
        )
        return self.create(env_type_value, config)

    def _create_basic_trading_env(self, config: Any) -> Any | None:
        """创建基础交易环境

        Args:
            config: 配置

        Returns:
            交易环境实例

        """
        # 安全访问config的market_data属性
        market_data = getattr(config, "market_data", None)
        if market_data is None or (hasattr(market_data, "empty") and market_data.empty):
            self.logger.warning("市场数据为空 创建模拟环境")
            return self._create_mock_trading_env(config)

        # 尝试使用实际 TradingEnv
        if HAS_TRADING_ENV:
            try:
                # 准备市场数据
                market_data = self._prepare_market_data(config)
                # 创建实际交易环境
                trading_env_class = globals().get("TradingEnv")
                if trading_env_class:
                    env = trading_env_class(
                        data=market_data,
                        window_size=getattr(config, "lookback_window", 10),
                        initial_balance=getattr(config, "initial_capital", 100000),
                        trader_id=f"rl_trader_{id(config)}",
                        risk_manager=None,  # 暂时禁用风控
                        enable_fundamental=False,  # 暂时禁用基本面分析
                        fundamental_analyzer=None,
                        fundamental_weight=0.0,
                        enable_valuation_deviation=False,
                    )
                    self.logger.info("成功创建实际TradingEnv环境")
                    return env
            except Exception as e:
                self.logger.warning(f"创建实际TradingEnv失败: {e} 将使用模拟环境")
                return self._create_mock_trading_env(config)
        else:
            # 使用模拟环境
            self.logger.info("使用模拟交易环境")
            return self._create_mock_trading_env(config)

    def _prepare_market_data(self, config: Any) -> Any:
        """准备市场数据

        Args:
            config: 配置

        Returns:
            处理后的市场数据

        """
        # 安全访问config的market_data属性
        market_data = getattr(config, "market_data", None)
        if market_data is not None:
            # 如果market_data有copy方法则调用，否则直接使用
            market_data = market_data.copy() if hasattr(market_data, "copy") else market_data
        else:
            # 创建空的列表作为默认数据
            market_data = []

        # 确保必要列存在
        required_columns = ["open", "high", "low", "close", "volume"]
        # 安全访问market_data的columns属性
        market_data_columns = getattr(
            market_data, "columns", [],
        )
        missing_columns = [col for col in required_columns if col not in market_data_columns]
        if missing_columns:
            self.logger.warning(f"缺少必要列 {missing_columns} 将使用模拟数据")
            # 创建模拟数据
            n_rows = (
                len(market_data)
                if hasattr(market_data, "__len__") and len(market_data) > 0
                else 100
            )
            for col in missing_columns:
                if col == "volume":
                    # 安全创建随机数据
                    volume_data = [1000 + (i % 9000) for i in range(n_rows)]  # 简单模拟
                    # 安全设置列数据，使用setattr而不是__setitem__
                    setattr(market_data, col, volume_data)
                else:
                    base_price = 100.0
                    # 安全创建随机数据
                    price_data = [base_price + (i % 10) for i in range(n_rows)]  # 简单模拟
                    # 安全设置列数据，使用setattr而不是__setitem__
                    setattr(market_data, col, price_data)

        # 添加技术指标(如果配置中指定了特征)
        # 安全访问config的features属性
        features = getattr(config, "features", None)
        if features:
            market_data = self._add_technical_indicators(market_data, features)

        return market_data

    def _add_technical_indicators(self, data: Any, features: list[str]) -> Any:
        """添加技术指标

        Args:
            data: 原始数据
            features: 需要的技术特征

        Returns:
            添加指标后的数据

        """
        # 如果data有copy方法则调用，否则直接使用
        result_data = data.copy() if hasattr(data, "copy") else data
        # 计算收益率
        if "returns" in features and "close" in getattr(data, "columns", []):
            # 安全计算收益率
            try:
                close_prices = data["close"]
                returns = [0.0]  # 第一天收益率为0
                for i in range(1, len(close_prices)):
                    if close_prices[i-1] != 0:
                        returns.append((close_prices[i] - close_prices[i-1]) / close_prices[i-1])
                    else:
                        returns.append(0.0)
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.returns = returns
            except Exception:
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.returns = [0.0] * len(data)  # 默认值

        # 计算波动率(简单版本)
        if "volatility" in features and "returns" in getattr(result_data, "columns", []):
            # 安全计算波动率
            try:
                returns = result_data["returns"]
                volatility = []
                window = min(20, len(returns))
                for i in range(len(returns)):
                    start_idx = max(0, i - window + 1)
                    window_returns = returns[start_idx:i+1]
                    if len(window_returns) > 1:
                        # 简单标准差计算
                        mean_return = sum(window_returns) / len(window_returns)
                        variance = sum(
                            (r - mean_return) ** 2 for r in window_returns
                        ) / len(window_returns)
                        volatility.append(variance ** 0.5)
                    else:
                        volatility.append(0.0)
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.volatility = volatility
            except Exception:
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.volatility = [0.0] * len(result_data)  # 默认值

        # 计算RSI(简单版本)
        if "rsi" in features and "close" in getattr(data, "columns", []):
            # 安全计算RSI
            try:
                close_prices = data["close"]
                delta = [0.0]  # 第一天变化为0
                for i in range(1, len(close_prices)):
                    delta.append(close_prices[i] - close_prices[i-1])

                # 计算平均增益和平均损失
                gains = [max(d, 0) for d in delta]
                losses = [max(-d, 0) for d in delta]

                # 14日平均
                avg_gains = []
                avg_losses = []
                for i in range(len(gains)):
                    if i < 14:
                        avg_gains.append(sum(gains[:i+1]) / (i+1) if i+1 > 0 else 0)
                        avg_losses.append(sum(losses[:i+1]) / (i+1) if i+1 > 0 else 0)
                    else:
                        avg_gains.append((avg_gains[-1] * 13 + gains[i]) / 14)
                        avg_losses.append((avg_losses[-1] * 13 + losses[i]) / 14)

                # 计算RS和RSI
                rsi = []
                for i in range(len(avg_gains)):
                    if avg_losses[i] != 0:
                        rs = avg_gains[i] / avg_losses[i]
                        rsi.append(100 - (100 / (1 + rs)))
                    else:
                        rsi.append(100 if avg_gains[i] > 0 else 50)

                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.rsi = rsi
            except Exception:
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.rsi = [50.0] * len(data)  # 默认值

        # 计算MACD(简单版本)
        if "macd" in features and "close" in getattr(data, "columns", []):
            # 安全计算MACD
            try:
                close_prices = data["close"]
                # 计算12日和26日EMA
                ema12 = []
                ema26 = []
                for i in range(len(close_prices)):
                    if i == 0:
                        ema12.append(close_prices[i])
                        ema26.append(close_prices[i])
                    else:
                        ema12.append(ema12[-1] * (11/13) + close_prices[i] * (2/13))
                        ema26.append(ema26[-1] * (25/27) + close_prices[i] * (2/27))

                # 计算MACD
                macd = [ema12[i] - ema26[i] for i in range(len(ema12))]
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.macd = macd
            except Exception:
                # 安全设置列数据，使用setattr而不是__setitem__
                result_data.macd = [0.0] * len(data)  # 默认值

        return result_data

    def _create_portfolio_env(self, config: Any) -> Any | None:
        """创建投资组合环境"""
        # 创建投资组合环境(待实现)
        return self._create_mock_env(config)

    def _create_market_making_env(self, config: Any) -> Any | None:
        """创建做市环境"""
        # 创建做市环境(待实现)
        return self._create_mock_env(config)

    def _create_arbitrage_env(self, config: Any) -> Any | None:
        """创建套利环境"""
        # 创建套利环境(待实现)
        return self._create_mock_env(config)

    def _create_mock_trading_env(self, config: Any) -> Any:
        """创建模拟交易环境

        Args:
            config: 配置

        Returns:
            模拟环境实例

        """
        return MockTradingEnv(config)

    def _create_mock_env(self, config: Any) -> Any:
        """创建通用模拟环境"""
        return MockTradingEnv(config)

    def _get_default_features(self) -> list[str]:
        """获取默认特征列表"""
        return ["open", "high", "low", "close", "volume", "returns", "volatility", "rsi", "macd"]

    def validate_config(self, config: Any) -> dict[str, Any]:
        """验证配置

        Args:
            config: 配置

        Returns:
            验证结果

        """
        validation_result = {"valid": True, "errors": [], "warnings": []}

        # 检查市场数据
        # 安全访问config的market_data属性
        market_data = getattr(config, "market_data", None)
        if market_data is None or (hasattr(market_data, "empty") and market_data.empty):
            validation_result["warnings"].append("市场数据为空")

        # 检查特征列
        # 安全访问config的features属性
        features = getattr(config, "features", None)
        if features:
            # 安全访问market_data的columns属性
            market_data_columns = (
                getattr(market_data, "columns", [])
                if market_data is not None
                else []
            )
            missing_features = [f for f in features if f not in market_data_columns]
            if missing_features:
                validation_result["errors"].append(f"缺少特征列 {missing_features}")
                validation_result["valid"] = False

        # 检查数据长度
        # 安全访问config的lookback_window属性
        lookback_window = getattr(config, "lookback_window", 10)
        market_data_length = (
            len(market_data)
            if market_data is not None and hasattr(market_data, "__len__")
            else 0
        )
        if market_data_length < lookback_window:
            validation_result["errors"].append(
                f"数据长度({market_data_length})小于历史窗口({lookback_window})",
            )
            validation_result["valid"] = False

        return validation_result

    def create(self, env_type: str, config: Any) -> Any:
        """创建环境的公共方法"""
        return self._create_instance(env_type, config)


class MockTradingEnv:
    """模拟交易环境

    用于缺少实际环境实例时提供替代功能
    主要用于测试和开发阶段
    """

    def __init__(self, config: Any):
        """初始化模拟环境"""
        self.config = config
        self.current_step = 0
        # 安全访问config的market_data属性
        market_data = getattr(config, "market_data", None)
        self.max_steps = (
            len(market_data)
            if market_data is not None and hasattr(market_data, "__len__")
            else 100
        )

        # 定义观察空间和动作空间
        if HAS_GYM_SUPPORT:
            if False:  # 暂时禁用gym相关功能
                pass

        self.logger = logging.getLogger(f"{__name__}.MockTradingEnv")
        self.logger.info("模拟交易环境初始化完成")

    def reset(self):
        """重置环境"""
        self.current_step = 0
        # 安全创建随机状态
        # 安全访问config的lookback_window属性
        lookback_window = getattr(self.config, "lookback_window", 10)
        state = [0.0] * (lookback_window * 5)  # 默认状态
        info = {}
        return state, info

    def step(self, action):
        """执行动作"""
        self.current_step += 1
        # 模拟状态转换
        # 安全访问config的lookback_window属性
        lookback_window = getattr(self.config, "lookback_window", 10)
        next_state = [0.0] * (lookback_window * 5)  # 默认状态
        # 模拟奖励
        reward = 0.0  # 默认奖励
        # 检查是否结束
        terminated = self.current_step >= self.max_steps
        truncated = False
        info = {"step": self.current_step, "portfolio_value": 100000}  # 默认投资组合价值
        return next_state, reward, terminated, truncated, info

    def render(self, mode="human"):
        """渲染环境"""
        render_attr = getattr(self.config, "render", False)
        if render_attr:
            print(f"Step: {self.current_step}/{self.max_steps}")

    def close(self):
        """关闭环境"""


# 全局工厂实例管理
_rl_environment_factory_instance = None


def get_rl_environment_factory() -> Any:
    """获取全局RL环境工厂实例(单例模式)

    Returns:
        RLEnvironmentFactory实例

    """
    global _rl_environment_factory_instance
    if _rl_environment_factory_instance is None:
        _rl_environment_factory_instance = RLEnvironmentFactory()
    return _rl_environment_factory_instance


def reset_rl_environment_factory() -> None:
    """重置全局RL环境工厂实例(主要用于测试)"""
    global _rl_environment_factory_instance
    _rl_environment_factory_instance = None
