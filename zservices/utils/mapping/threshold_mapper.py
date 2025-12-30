"""阈值映射器模块

提供环境指标到策略阈值的映射功能，支持动态阈值计算和多策略配置。
根据市场环境指标(如波动率、趋势强度等)动态计算各策略阈值参数。
核心组件：
- ThresholdMapper: 阈值映射器
- 支持多种映射策略和算法
- 提供环境适应性阈值调整
"""

import logging
import math
from dataclasses import dataclass, field
from enum import Enum

from .mapping_config_manager import MappingConfigManager

logger = logging.getLogger(__name__)


class ThresholdMappingStrategy(Enum):
    """阈值映射策略枚举"""

    LINEAR = "linear"  # 线性映射
    LOGARITHMIC = "logarithmic"  # 对数映射
    EXPONENTIAL = "exponential"  # 指数映射
    SIGMOID = "sigmoid"  # Sigmoid映射
    PIECEWISE = "piecewise"  # 分段映射
    ADAPTIVE = "adaptive"  # 自适应映射


@dataclass
class ThresholdRange:
    """阈值范围定义"""

    min_value: float = 0.0
    max_value: float = 1.0
    default_value: float = 0.5
    step_size: float = 0.01

    def validate_value(self, value: float) -> float:
        """验证并调整阈值到有效范围"""
        return max(self.min_value, min(self.max_value, value))

    def get_normalized_value(self, value: float) -> float:
        """获取归一化的阈值(0-1范围)"""
        if self.max_value == self.min_value:
            return 0.0
        return (value - self.min_value) / (self.max_value - self.min_value)


@dataclass
class MappingConfig:
    """映射配置"""

    strategy: ThresholdMappingStrategy = ThresholdMappingStrategy.LINEAR
    base_thresholds: dict[str, float] = field(default_factory=dict)
    threshold_ranges: dict[str, ThresholdRange] = field(default_factory=dict)
    sensitivity: float = 1.0
    smoothing_factor: float = 0.1
    min_adjustment_ratio: float = 0.5
    max_adjustment_ratio: float = 2.0


class ThresholdMapper:
    """阈值映射器

    负责将市场环境指标映射为具体的策略阈值参数。
    支持多种映射策略，能够根据市场状况动态调整阈值。
    """

    def __init__(self, config_manager: MappingConfigManager | None = None):
        """初始化阈值映射器

        Args:
            config_manager: 配置管理器实例

        """
        self.config_manager = config_manager or MappingConfigManager()
        self._mapping_configs: dict[str, MappingConfig] = {}
        self._load_mapping_configs()
        logger.info("阈值映射器初始化完成")

    def _load_mapping_configs(self) -> None:
        """加载映射配置"""
        try:
            # 获取阈值配置
            self.config_manager.get_threshold_config()

            # 加载默认映射配置
            self._mapping_configs["default"] = MappingConfig(
                strategy=ThresholdMappingStrategy.LINEAR,
                base_thresholds={
                    "volatility_threshold": 0.02,
                    "trend_strength_threshold": 0.1,
                    "volume_ratio_threshold": 1.5,
                    "momentum_threshold": 0.05,
                    "reversal_threshold": 0.03,
                },
                threshold_ranges={
                    "volatility_threshold": ThresholdRange(0.005, 0.1, 0.02),
                    "trend_strength_threshold": ThresholdRange(0.01, 0.5, 0.1),
                    "volume_ratio_threshold": ThresholdRange(0.5, 5.0, 1.5),
                    "momentum_threshold": ThresholdRange(0.01, 0.2, 0.05),
                    "reversal_threshold": ThresholdRange(0.005, 0.1, 0.03),
                },
            )

            # 加载保守策略配置
            self._mapping_configs["conservative"] = MappingConfig(
                strategy=ThresholdMappingStrategy.LOGARITHMIC,
                base_thresholds={
                    "volatility_threshold": 0.015,
                    "trend_strength_threshold": 0.15,
                    "volume_ratio_threshold": 1.2,
                    "momentum_threshold": 0.03,
                    "reversal_threshold": 0.025,
                },
                sensitivity=0.7,
                smoothing_factor=0.15,
            )

            # 加载激进策略配置
            self._mapping_configs["aggressive"] = MappingConfig(
                strategy=ThresholdMappingStrategy.EXPONENTIAL,
                base_thresholds={
                    "volatility_threshold": 0.03,
                    "trend_strength_threshold": 0.08,
                    "volume_ratio_threshold": 2.0,
                    "momentum_threshold": 0.08,
                    "reversal_threshold": 0.04,
                },
                sensitivity=1.5,
                smoothing_factor=0.05,
            )

            logger.info(f"成功加载{len(self._mapping_configs)}个阈值映射配置")
        except Exception as e:
            logger.error(f"加载阈值映射配置失败: {e}")
            self._mapping_configs["default"] = MappingConfig()

    def map_environment_to_threshold(
        self,
        env_indicators: dict[str, float],
        strategy: str = "default",
    ) -> dict[str, float]:
        """映射环境指标到策略阈值

        Args:
            env_indicators: 环境指标字典
            strategy: 策略名称

        Returns:
            映射后的阈值字典

        """
        if strategy not in self._mapping_configs:
            logger.warning(f"未找到策略'{strategy}'的配置，使用默认策略")
            strategy = "default"

        config = self._mapping_configs[strategy]
        result_thresholds = {}

        try:
            for threshold_name, base_value in config.base_thresholds.items():
                # 根据映射策略计算调整后的阈值
                adjusted_value = self._calculate_adjusted_threshold(
                    threshold_name,
                    base_value,
                    env_indicators,
                    config,
                )

                # 应用阈值范围限制
                if threshold_name in config.threshold_ranges:
                    threshold_range = config.threshold_ranges[threshold_name]
                    adjusted_value = threshold_range.validate_value(adjusted_value)

                result_thresholds[threshold_name] = adjusted_value

            logger.debug(f"策略'{strategy}'阈值映射完成: {result_thresholds}")
            return result_thresholds
        except Exception as e:
            logger.error(f"阈值映射过程中发生错误: {e}")
            return config.base_thresholds.copy()

    def batch_map_thresholds(
        self,
        environments: list[dict[str, float]],
        strategy: str = "default",
    ) -> list[dict[str, float]]:
        """批量映射阈值（同一策略）"""
        return [self.map_environment_to_threshold(env, strategy) for env in environments]

    def get_supported_strategies(self) -> list[str]:
        """返回支持的阈值映射策略列表"""
        return list(self._mapping_configs.keys())

    def validate_environment_indicators(self, env_indicators: dict[str, float]) -> dict[str, object]:
        """验证环境指标的基本口径（仅做轻量校验，不改业务语义）"""
        invalid: list[str] = []
        for k, v in env_indicators.items():
            try:
                float(v)
            except Exception:
                invalid.append(str(k))

        return {
            "valid": len(invalid) == 0,
            "invalid_keys": invalid,
            "count": len(env_indicators),
        }

    def _calculate_adjusted_threshold(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """计算调整后的阈值

        Args:
            threshold_name: 阈值名称
            base_value: 基准阈值
            env_indicators: 环境指标
            config: 映射配置

        Returns:
            调整后的阈值

        """
        if config.strategy == ThresholdMappingStrategy.LINEAR:
            return self._linear_mapping(threshold_name, base_value, env_indicators, config)
        if config.strategy == ThresholdMappingStrategy.LOGARITHMIC:
            return self._logarithmic_mapping(threshold_name, base_value, env_indicators, config)
        if config.strategy == ThresholdMappingStrategy.EXPONENTIAL:
            return self._exponential_mapping(threshold_name, base_value, env_indicators, config)
        if config.strategy == ThresholdMappingStrategy.SIGMOID:
            return self._sigmoid_mapping(threshold_name, base_value, env_indicators, config)
        if config.strategy == ThresholdMappingStrategy.PIECEWISE:
            return self._piecewise_mapping(threshold_name, base_value, env_indicators, config)
        if config.strategy == ThresholdMappingStrategy.ADAPTIVE:
            return self._adaptive_mapping(threshold_name, base_value, env_indicators, config)
        return base_value

    def _linear_mapping(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """线性映射策略"""
        # 定义环境指标对阈值的线性关系
        indicator_weights = {
            "volatility": 0.4,
            "trend_strength": 0.3,
            "volume_ratio": 0.2,
            "momentum": 0.1,
        }

        adjustment_factor = 1.0
        for indicator, weight in indicator_weights.items():
            if indicator in env_indicators:
                # 标准化指标值(假设指标值在0-1范围内)
                normalized_value = min(1.0, max(0.0, env_indicators[indicator]))
                adjustment_factor += weight * (normalized_value - 0.5) * config.sensitivity

        # 应用调整比例限制
        adjustment_factor = max(
            config.min_adjustment_ratio,
            min(config.max_adjustment_ratio, adjustment_factor),
        )
        return base_value * adjustment_factor

    def _logarithmic_mapping(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """对数映射策略"""
        volatility = env_indicators.get("volatility", 0.02)
        # 对数调整，波动率高时更保守
        log_factor = math.log(1 + volatility * 10) / math.log(11)  # 归一化到0-1
        adjustment = 1 + log_factor * config.sensitivity * 0.5
        return base_value * adjustment

    def _exponential_mapping(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """指数映射策略"""
        trend_strength = env_indicators.get("trend_strength", 0.1)
        # 指数调整，趋势强时更激进
        exp_factor = (math.exp(trend_strength * 5) - 1) / (math.exp(5) - 1)  # 归一化
        adjustment = 1 + exp_factor * config.sensitivity * 0.3
        return base_value * adjustment

    def _sigmoid_mapping(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """Sigmoid映射策略"""
        # 使用Sigmoid函数进行平滑调整
        momentum = env_indicators.get("momentum", 0.0)
        sigmoid_factor = 1 / (1 + math.exp(-momentum * 10))  # 归一化到0-1
        adjustment = 1 + (sigmoid_factor - 0.5) * config.sensitivity * 0.4
        return base_value * adjustment

    def _piecewise_mapping(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """分段映射策略"""
        volume_ratio = env_indicators.get("volume_ratio", 1.0)

        # 分段调整逻辑
        if volume_ratio < 0.8:
            # 低成交量，保守调整
            adjustment = 0.8
        elif volume_ratio < 1.2:
            # 正常成交量，基准调整
            adjustment = 1.0
        elif volume_ratio < 2.0:
            # 高成交量，适度激进
            adjustment = 1.2
        else:
            # 极高成交量，保守调整
            adjustment = 0.9

        return base_value * adjustment * config.sensitivity

    def _adaptive_mapping(
        self,
        threshold_name: str,
        base_value: float,
        env_indicators: dict[str, float],
        config: MappingConfig,
    ) -> float:
        """自适应映射策略"""
        # 综合多个指标进行自适应调整
        volatility = env_indicators.get("volatility", 0.02)
        trend_strength = env_indicators.get("trend_strength", 0.1)
        volume_ratio = env_indicators.get("volume_ratio", 1.0)
        momentum = env_indicators.get("momentum", 0.0)

        # 计算综合调整因子
        volatility_factor = 1 - min(volatility * 10, 0.5)  # 波动率高时保守
        trend_factor = 1 + trend_strength * 2  # 趋势强时激进
        volume_factor = 1 + (volume_ratio - 1) * 0.3  # 成交量适中
        momentum_factor = 1 + momentum * 3  # 动量强时激进

        # 加权平均
        adjustment = (
            volatility_factor * 0.3
            + trend_factor * 0.3
            + volume_factor * 0.2
            + momentum_factor * 0.2
        )

        # 应用平滑因子
        adjustment = config.smoothing_factor * adjustment + (1 - config.smoothing_factor) * 1.0

        return base_value * adjustment

    def get_available_strategies(self) -> list[str]:
        """获取可用的策略列表

        Returns:
            策略名称列表

        """
        return list(self._mapping_configs.keys())

    def get_strategy_config(self, strategy: str) -> MappingConfig | None:
        """获取策略配置

        Args:
            strategy: 策略名称

        Returns:
            策略配置，如果不存在则返回None

        """
        return self._mapping_configs.get(strategy)

    def add_strategy_config(self, strategy: str, config: MappingConfig) -> None:
        """添加策略配置

        Args:
            strategy: 策略名称
            config: 策略配置

        """
        self._mapping_configs[strategy] = config
        logger.info(f"添加策略配置: {strategy}")

    def remove_strategy_config(self, strategy: str) -> bool:
        """移除策略配置

        Args:
            strategy: 策略名称

        Returns:
            是否成功移除

        """
        if strategy in self._mapping_configs and strategy != "default":
            del self._mapping_configs[strategy]
            logger.info(f"移除策略配置: {strategy}")
            return True
        return False

    def validate_threshold(
        self,
        threshold_name: str,
        value: float,
        strategy: str = "default",
    ) -> bool:
        """验证阈值是否有用

        Args:
            threshold_name: 阈值名称
            value: 阈值值
            strategy: 策略名称

        Returns:
            阈值是否有用

        """
        if strategy not in self._mapping_configs:
            return False

        config = self._mapping_configs[strategy]
        if threshold_name not in config.threshold_ranges:
            return True  # 如果没有范围限制，默认有用
        threshold_range = config.threshold_ranges[threshold_name]
        return threshold_range.min_value <= value <= threshold_range.max_value

    def get_threshold_range(
        self,
        threshold_name: str,
        strategy: str = "default",
    ) -> ThresholdRange | None:
        """获取阈值范围

        Args:
            threshold_name: 阈值名称
            strategy: 策略名称

        Returns:
            阈值范围，如果不存在则返回None

        """
        if strategy not in self._mapping_configs:
            return None

        config = self._mapping_configs[strategy]
        return config.threshold_ranges.get(threshold_name)

    def update_base_threshold(
        self,
        threshold_name: str,
        value: float,
        strategy: str = "default",
    ) -> bool:
        """更新基准阈值

        Args:
            threshold_name: 阈值名称
            value: 新阈值值
            strategy: 策略名称

        Returns:
            是否成功更新

        """
        if strategy not in self._mapping_configs:
            return False

        config = self._mapping_configs[strategy]
        if threshold_name in config.base_thresholds:
            config.base_thresholds[threshold_name] = value
            logger.info(f"更新基准阈值 {threshold_name} = {value} (策略: {strategy})")
            return True
        return False
