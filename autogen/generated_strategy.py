"""
动态生成的策略类，基于配置参数动态构建策略逻辑
"""

import importlib
import logging
from dataclasses import dataclass
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class GeneratedStrategyConfig:
    """
    动态生成策略的配置类，使用dataclass。
    策略逻辑由输入参数动态定义，包括使用哪些指标、如何组合它们以及交易逻辑。
    """

    id: str
    name: str
    version: str
    description: str
    parameters: dict[str, Any]
    indicators: dict[str, dict[str, Any]]
    decision_logic: dict[str, Any]
    risk_management: dict[str, Any]


class GeneratedStrategy:
    """
    动态生成的策略类，基于配置参数动态构建策略逻辑
    """

    def __init__(self, config: GeneratedStrategyConfig):
        """
        初始化动态生成的策略

        Args:
            config: 策略配置对象
        """
        self.config = config
        self.logger = logging.getLogger(f"{__name__}.{config.name}")
        self.indicators = self._initialize_indicators()

    def _initialize_indicators(self) -> dict[str, Any]:
        """
        根据配置初始化技术指标

        Returns:
            Dict[str, Any]: 指标实例字典
        """
        indicators = {}
        for indicator_id, indicator_config in self.config.indicators.items():
            indicator_instance = self._create_indicator_instance(indicator_config)
            if indicator_instance:
                indicators[indicator_id] = indicator_instance
        return indicators

    def _create_indicator_instance(self, config: dict[str, Any]) -> Any | None:
        """
        根据配置创建单个指标实例

        Args:
            config: 指标配置

        Returns:
            Optional[Any]: 指标实例或None（如果创建失败）
        """
        class_path = config.get("indicator_class")
        indicator_name = config.get("name")

        if not class_path:
            self.logger.warning(
                f"Indicator '{indicator_name}' configuration missing 'indicator_class' field, "
                + "skipping this indicator."
            )
            return None

        indicator_params = {
            k: v for k, v in config.items() if k not in ["id", "name", "indicator_class"]
        }

        try:
            module_path, class_name = class_path.rsplit(".", 1)
            module = importlib.import_module(module_path)
            indicator_class = getattr(module, class_name)
        except (ImportError, AttributeError, ValueError) as e:
            self.logger.error(f"Unable to load indicator class from path '{class_path}': {e}")
            return None

        try:
            return indicator_class(**indicator_params)
        except Exception as e:
            self.logger.error(
                f"Failed to create indicator '{indicator_name}' ({class_path}) instance: {e}"
            )
            return None

    def _core_decision_logic(self, data, market_data=None, portfolio=None):
        """Execute strategy logic on each time slice."""
        indicator_values = {}
        for instance_id, indicator in self.indicators.items():
            try:
                # Calculate indicator value
                value = indicator.calculate(data)
                indicator_values[instance_id] = value
            except Exception as e:
                self.logger.error(f"Indicator {instance_id} calculation failed: {e}")
                continue

        # Apply decision logic based on indicator values
        decision = self._apply_decision_logic(indicator_values, market_data, portfolio)
        return decision

    def _apply_decision_logic(self, indicator_values, market_data=None, portfolio=None):
        """Apply configured decision logic."""
        # This is a simplified example
        # In practice, this would implement the actual decision logic
        # based on the indicator values and configuration
        return {"action": "hold", "confidence": 0.5, "reason": "Default decision"}

    def execute(self, data: pd.DataFrame, market_data=None, portfolio=None):
        """
        执行策略

        Args:
            data: 市场数据
            market_data: 市场环境数据（可选）
            portfolio: 投资组合数据（可选）

        Returns:
            策略决策结果
        """
        try:
            decision = self._core_decision_logic(data, market_data, portfolio)
            return decision
        except Exception as e:
            self.logger.error(f"Strategy execution failed: {e}")
            return {"action": "hold", "confidence": 0.0, "reason": f"Error: {e}"}

    def generate_signal(
        self, timestamp: pd.Timestamp, market_snapshot: dict[str, Any], market_data: pd.DataFrame
    ) -> dict[str, float]:
        """
        生成交易信号（兼容BaseStrategy接口）

        Args:
            timestamp: 当前时间戳
            market_snapshot: 市场快照数据
            market_data: 历史市场数据

        Returns:
            目标仓位字典 {symbol: target_position}
        """
        try:
            # 调用核心决策逻辑
            decision = self._core_decision_logic(market_data)

            # 转换为BaseStrategy兼容的格式
            target_positions = {}

            # 从market_snapshot或market_data中获取symbol列表
            symbols = list(market_snapshot.keys()) if market_snapshot else []
            if not symbols and not market_data.empty:
                # 尝试从market_data的列中提取symbol信息
                symbols = [
                    col
                    for col in market_data.columns
                    if col not in ["timestamp", "date", "open", "high", "low", "close", "volume"]
                ]
                if not symbols:
                    symbols = ["default_symbol"]  # 默认symbol

            # 根据决策结果设置目标仓位
            for symbol in symbols:
                if decision["action"] == "buy":
                    target_positions[symbol] = decision.get("position_size", 0.1)
                elif decision["action"] == "sell":
                    target_positions[symbol] = -decision.get("position_size", 0.1)
                else:  # hold
                    target_positions[symbol] = 0.0

            return target_positions

        except Exception as e:
            logger.error(f"生成交易信号时发生错误: {e}")
            # 返回空仓位作为安全默认值
            symbols = market_snapshot.keys() if market_snapshot else ["default_symbol"]
            return {symbol: 0.0 for symbol in symbols}

    def generate_signals(
        self, timestamp: pd.Timestamp, market_snapshot: dict[str, Any], market_data: pd.DataFrame
    ) -> dict[str, float]:
        """
        生成交易信号（BaseStrategy标准接口）

        Args:
            timestamp: 当前时间戳
            market_snapshot: 市场快照数据
            market_data: 历史市场数据

        Returns:
            目标仓位字典 {symbol: target_position}
        """
        return self.generate_signal(timestamp, market_snapshot, market_data)
