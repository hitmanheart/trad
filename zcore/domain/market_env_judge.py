"""市场环境识别器

基于666目录设计，适配现有数据结构，提供市场环境识别和特征提取功能。
与现有架构完美融合，使用统一的配置管理和日志系统。
"""

import logging
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

from config.unified_config_v2 import UnifiedConfigManagerV2
from share.types.business_types import TraderType

logger = logging.getLogger(__name__)


class MarketEnvironment(Enum):
    """市场环境类型

    基于技术分析和量化指标定义的市场环境分类，
    为不同交易员类型提供环境适应性分析基础。
    """

    BULL_MARKET = "bull_market"      # 牛市 - 持续上涨趋势
    BEAR_MARKET = "bear_market"      # 熊市 - 持续下跌趋势
    SIDEWAYS_MARKET = "sideways"     # 震荡市 - 横盘整理
    HIGH_VOLATILITY = "high_vol"     # 高波动 - 价格剧烈波动
    LOW_VOLATILITY = "low_vol"       # 低波动 - 价格相对稳定

    def __str__(self) -> str:
        return self.value

    @property
    def environment(self) -> str:
        """获取环境值，向后兼容属性"""
        return self.value

    @classmethod
    def from_string(cls, value: str) -> "MarketEnvironment":
        """从字符串创建MarketEnvironment实例"""
        for env_type in cls:
            if env_type.value == value.lower():
                return env_type
        raise ValueError(f"Unknown market environment: {value}")


class MarketEnvJudge:
    """市场环境识别器

    基于技术指标和统计特征识别市场环境，为交易员类型适应性分析提供基础。
    集成现有配置管理体系，确保与系统架构无缝融合。
    """

    def __init__(self, config_manager: UnifiedConfigManagerV2 = None):
        """初始化市场环境识别器

        Args:
            config_manager: 配置管理器实例，如果为None则创建新实例

        """
        self.logger = logger  # 使用模块级logger
        self.config_manager = config_manager or UnifiedConfigManagerV2()
        # 使用向后兼容的配置获取方式
        from config.unified_config_v2 import get_config
        self.env_config = get_config("market_environment", {})

        # 默认配置参数
        self._default_config = {
            "trend_window": 20,           # 趋势判断窗口期
            "volatility_window": 10,      # 波动率计算窗口期
            "bull_threshold": 0.05,       # 牛市判断阈值（5%涨幅）
            "bear_threshold": -0.05,      # 熊市判断阈值（5%跌幅）
            "high_vol_threshold": 0.02,   # 高波动阈值（2%日波动率）
            "low_vol_threshold": 0.005,   # 低波动阈值（0.5%日波动率）
            "sideways_range": 0.03,       # 震荡市判断范围（3%）
        }

        # 合并配置
        self.config = {**self._default_config, **self.env_config}

        self.logger.info(f"市场环境识别器初始化完成，配置: {self.config}")

    def identify_market_environment(self, data: pd.DataFrame,
                                  window: int = 20) -> MarketEnvironment:
        """识别市场环境

        基于价格数据和技术指标识别当前市场环境类型。

        Args:
            data: 包含OHLCV数据的DataFrame，必须包含'close'列
            window: 分析窗口期，如果为None则使用配置中的默认值

        Returns:
            MarketEnvironment: 识别出的市场环境类型

        Raises:
            ValueError: 当数据格式不正确或缺少必要列时

        """
        if data.empty:
            raise ValueError("输入数据不能为空")

        if "close" not in data.columns:
            raise ValueError("数据必须包含'close'列")

        if len(data) < window:
            self.logger.warning(f"数据长度({len(data)})小于分析窗口({window})，使用全部数据")
            window = len(data)

        try:
            # 提取环境特征
            features = self.get_environment_features(data, window)

            # 基于特征判断环境类型
            environment = self._classify_environment(features)

            self.logger.info(f"识别市场环境: {environment.value}, 特征: {features}")
            return environment

        except Exception as e:
            self.logger.error(f"市场环境识别失败: {e}")
            # 返回默认环境类型
            return MarketEnvironment.SIDEWAYS_MARKET

    def partition_data_by_environment(
        self, data: pd.DataFrame,
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """按环境分区数据

        将历史数据按照不同的市场环境进行分区，为环境特定的模型训练提供数据基础。

        Args:
            data: 历史价格数据DataFrame

        Returns:
            Dict[MarketEnvironment, pd.DataFrame]: 按环境类型分区的数据字典

        """
        if data.empty:
            return {}

        partitions = {}
        window = self.config["trend_window"]

        # 滑动窗口分析，为每个时间点识别环境
        environments = []

        for i in range(window, len(data)):
            window_data = data.iloc[i-window:i+1]
            env = self.identify_market_environment(window_data, window)
            environments.append((data.index[i], env))

        # 按环境类型分组数据
        for env_type in MarketEnvironment:
            env_indices = [idx for idx, env in environments if env == env_type]
            if env_indices:
                partitions[env_type] = data.loc[env_indices]
            else:
                partitions[env_type] = pd.DataFrame()

        # 记录分区统计信息
        partition_stats = {env.value: len(df) for env, df in partitions.items()}
        self.logger.info(f"数据分区完成，各环境数据量: {partition_stats}")

        return partitions

    def get_environment_features(self, data: pd.DataFrame, window: int = None) -> dict[str, float]:
        """提取环境特征

        计算用于环境识别的技术指标和统计特征。

        Args:
            data: 价格数据DataFrame
            window: 计算窗口期

        Returns:
            Dict[str, float]: 环境特征字典

        """
        window = window or self.config["trend_window"]
        vol_window = self.config["volatility_window"]

        if len(data) < max(window, vol_window):
            # 数据不足时使用全部数据
            window = min(window, len(data))
            vol_window = min(vol_window, len(data))

        features = {}

        try:
            # 价格相关特征
            close_prices = data["close"].values

            # 1. 趋势特征 - 价格变化率
            if len(close_prices) >= window:
                price_change = (close_prices[-1] - close_prices[-window]) / close_prices[-window]
                features["trend_return"] = price_change
            else:
                features["trend_return"] = 0.0

            # 2. 波动率特征 - 日收益率标准差
            if len(close_prices) >= vol_window:
                returns = np.diff(close_prices[-vol_window:]) / close_prices[-vol_window:-1]
                features["volatility"] = np.std(returns) if len(returns) > 1 else 0.0
            else:
                features["volatility"] = 0.0

            # 3. 价格区间特征 - 最高最低价差
            if len(close_prices) >= window:
                high_prices = data["high"].values[-window:]
                low_prices = data["low"].values[-window:]
                mean_price = np.mean(close_prices[-window:])
                price_range = (np.max(high_prices) - np.min(low_prices)) / mean_price
                features["price_range"] = price_range
            else:
                features["price_range"] = 0.0

            # 4. 成交量特征（如果存在）
            if "volume" in data.columns and len(data) >= vol_window:
                volume_data = data["volume"].values[-vol_window:]
                volume_mean = np.mean(volume_data)
                volume_std = np.std(volume_data)
                features["volume_cv"] = volume_std / volume_mean if volume_mean > 0 else 0.0
            else:
                features["volume_cv"] = 0.0

            # 5. 移动平均特征
            if len(close_prices) >= window:
                ma = np.mean(close_prices[-window:])
                features["price_to_ma"] = (close_prices[-1] - ma) / ma
            else:
                features["price_to_ma"] = 0.0

        except Exception as e:
            self.logger.error(f"特征提取失败: {e}")
            # 返回默认特征
            features = {
                "trend_return": 0.0,
                "volatility": 0.0,
                "price_range": 0.0,
                "volume_cv": 0.0,
                "price_to_ma": 0.0,
            }

        return features

    def validate_environment_partition(
        self, partitions: dict[MarketEnvironment, pd.DataFrame],
    ) -> bool:
        """验证环境分区有效性

        检查分区结果的合理性和完整性。

        Args:
            partitions: 环境分区字典

        Returns:
            bool: 分区是否有效

        """
        if not partitions:
            self.logger.warning("分区结果为空")
            return False

        # 检查是否所有环境类型都存在
        missing_envs = []
        for env_type in MarketEnvironment:
            if env_type not in partitions:
                missing_envs.append(env_type.value)

        if missing_envs:
            self.logger.warning(f"缺少环境类型: {missing_envs}")

        # 检查数据分布
        total_samples = sum(len(df) for df in partitions.values())
        if total_samples == 0:
            self.logger.error("所有分区都为空")
            return False

        # 检查分区平衡性
        env_ratios = {}
        for env_type, df in partitions.items():
            ratio = len(df) / total_samples if total_samples > 0 else 0
            env_ratios[env_type.value] = ratio

        self.logger.info(f"环境分区比例: {env_ratios}")

        # 基本有效性检查：至少有一个环境包含数据
        has_data = any(len(df) > 0 for df in partitions.values())

        if not has_data:
            self.logger.error("所有环境分区都没有数据")
            return False

        return True

    def _classify_environment(self, features: dict[str, float]) -> MarketEnvironment:
        """基于特征分类环境类型

        Args:
            features: 环境特征字典

        Returns:
            MarketEnvironment: 分类结果

        """
        trend_return = features.get("trend_return", 0.0)
        volatility = features.get("volatility", 0.0)

        # 优先判断波动率环境
        if volatility > self.config["high_vol_threshold"]:
            return MarketEnvironment.HIGH_VOLATILITY
        if volatility < self.config["low_vol_threshold"]:
            return MarketEnvironment.LOW_VOLATILITY

        # 其次判断趋势环境
        if trend_return > self.config["bull_threshold"]:
            return MarketEnvironment.BULL_MARKET
        if trend_return < self.config["bear_threshold"]:
            return MarketEnvironment.BEAR_MARKET
        return MarketEnvironment.SIDEWAYS_MARKET

    def get_trader_environment_affinity(self, trader_type: TraderType,
                                      environment: MarketEnvironment) -> float:
        """获取交易员类型对特定环境的适应性评分

        Args:
            trader_type: 交易员类型
            environment: 市场环境

        Returns:
            float: 适应性评分 (0.0-1.0)

        """
        # 交易员类型与环境适应性映射
        affinity_matrix = {
            TraderType.STABLE: {
                MarketEnvironment.LOW_VOLATILITY: 0.9,
                MarketEnvironment.SIDEWAYS_MARKET: 0.8,
                MarketEnvironment.BULL_MARKET: 0.7,
                MarketEnvironment.BEAR_MARKET: 0.6,
                MarketEnvironment.HIGH_VOLATILITY: 0.3,
            },
            TraderType.TREND: {
                MarketEnvironment.BULL_MARKET: 0.9,
                MarketEnvironment.BEAR_MARKET: 0.9,
                MarketEnvironment.HIGH_VOLATILITY: 0.7,
                MarketEnvironment.SIDEWAYS_MARKET: 0.4,
                MarketEnvironment.LOW_VOLATILITY: 0.5,
            },
            TraderType.OPPORTUNISTIC: {
                MarketEnvironment.HIGH_VOLATILITY: 0.9,
                MarketEnvironment.SIDEWAYS_MARKET: 0.8,
                MarketEnvironment.BULL_MARKET: 0.7,
                MarketEnvironment.BEAR_MARKET: 0.7,
                MarketEnvironment.LOW_VOLATILITY: 0.4,
            },
            TraderType.EXPLORER: {
                MarketEnvironment.HIGH_VOLATILITY: 0.8,
                MarketEnvironment.BULL_MARKET: 0.7,
                MarketEnvironment.BEAR_MARKET: 0.7,
                MarketEnvironment.SIDEWAYS_MARKET: 0.6,
                MarketEnvironment.LOW_VOLATILITY: 0.5,
            },
        }

        return affinity_matrix.get(trader_type, {}).get(environment, 0.5)

    def get_trader_environment_score(
        self,
        trader_type: TraderType,
        data: Any,
        window: int = 20,
        environment: MarketEnvironment | str | None = None,
    ) -> float:
        """获取交易员类型在特定环境下的适应性评分

        Args:
            trader_type: 交易员类型
            data: 市场环境或用于识别环境的数据（DataFrame/契约对象等）
            window: 识别窗口（当 data 为原始数据时使用）
            environment: 显式传入的环境（兼容契约要求），优先于 data 推断

        Returns:
            float: 适应性评分 (0.0-1.0)

        """
        try:
            # 兼容：显式传入环境时优先使用
            if environment:
                environment = (
                    environment
                    if isinstance(environment, MarketEnvironment)
                    else MarketEnvironment.from_string(str(environment))
                )
            # 兼容：允许直接传 MarketEnvironment
            elif isinstance(data, MarketEnvironment):
                environment = data
            # 兼容：允许传入带 environment 字段的契约对象（如 MarketEnvJudgeOutputContract）
            elif hasattr(data, "environment"):
                environment = data.environment
            else:
                # 兜底：尝试从原始数据识别市场环境
                environment = self.identify_market_environment(data, window=window)

            # 获取适应性评分
            score = self.get_trader_environment_affinity(trader_type, environment)

            self.logger.debug(
                f"交易员类型 {trader_type.value} 在环境 {environment.value} 下的评分: {score}",
            )

            return score

        except Exception as e:
            self.logger.error(f"计算交易员环境评分失败: {e}")
            return 0.5  # 返回中性评分
