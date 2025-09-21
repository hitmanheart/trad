#!/usr/bin/env python3
"""
稳定交易者策略模块
"""

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class TraderStable:
    """稳定交易者策略类"""

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化稳定交易者策略

        Args:
            config: 配置参数
        """
        self.config = config or {}
        self.short_term_days = self.config.get("short_term_days", 30)
        self.risk_threshold = self.config.get("risk_threshold", 0.05)
        self.position_size = self.config.get("position_size", 0.1)

        # 初始化估值偏差检测配置
        self._init_valuation_config()

        logger.info(f"稳定交易者策略初始化完成，短期窗口: {self.short_term_days}天")

    def _init_valuation_config(self):
        """初始化估值偏差检测配置"""
        try:
            from config.time_window_config import TimeWindowConfigManager

            config_manager = TimeWindowConfigManager()
            self.short_term_days = config_manager.get_window_days("valuation_deviation_short_term")
            logger.debug(f"使用配置的时间窗口进行估值偏差检测: {self.short_term_days}天")
        except Exception as e:
            # 向后兼容，配置加载失败时使用默认值
            logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
            self.short_term_days = 30  # 30天短期时间窗口

    def generate_signals(self, data: pd.DataFrame) -> dict[str, Any]:
        """
        生成交易信号

        Args:
            data: 市场数据

        Returns:
            交易信号字典
        """
        try:
            if data.empty:
                return {"action": "hold", "position": 0.0, "confidence": 0.0}

            # 计算技术指标
            signals = self._calculate_technical_signals(data)

            # 风险评估
            risk_score = self._assess_risk(data)

            # 生成最终信号
            final_signal = self._combine_signals(signals, risk_score)

            return final_signal

        except Exception as e:
            logger.error(f"生成交易信号时发生错误: {e}")
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def _calculate_technical_signals(self, data: pd.DataFrame) -> dict[str, float]:
        """计算技术指标信号"""
        signals = {}

        try:
            # 移动平均线信号
            if len(data) >= 20:
                ma_short = data["close"].rolling(window=5).mean().iloc[-1]
                ma_long = data["close"].rolling(window=20).mean().iloc[-1]
                current_price = data["close"].iloc[-1]

                if ma_short > ma_long and current_price > ma_short:
                    signals["ma_signal"] = 1.0  # 买入信号
                elif ma_short < ma_long and current_price < ma_short:
                    signals["ma_signal"] = -1.0  # 卖出信号
                else:
                    signals["ma_signal"] = 0.0  # 持有信号

            # RSI信号
            if len(data) >= 14:
                rsi = self._calculate_rsi(data["close"], 14)
                if rsi < 30:
                    signals["rsi_signal"] = 1.0  # 超卖，买入
                elif rsi > 70:
                    signals["rsi_signal"] = -1.0  # 超买，卖出
                else:
                    signals["rsi_signal"] = 0.0

            # 成交量信号
            if len(data) >= 10:
                volume_ma = data["volume"].rolling(window=10).mean().iloc[-1]
                current_volume = data["volume"].iloc[-1]

                if current_volume > volume_ma * 1.5:
                    signals["volume_signal"] = 0.5  # 成交量放大
                else:
                    signals["volume_signal"] = 0.0

        except Exception as e:
            logger.error(f"计算技术指标时发生错误: {e}")
            signals = {"ma_signal": 0.0, "rsi_signal": 0.0, "volume_signal": 0.0}

        return signals

    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> float:
        """计算RSI指标"""
        try:
            delta = prices.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

            rs = gain / loss
            rsi = 100 - (100 / (1 + rs))

            return rsi.iloc[-1] if not rsi.empty else 50.0

        except Exception as e:
            logger.error(f"计算RSI时发生错误: {e}")
            return 50.0

    def _assess_risk(self, data: pd.DataFrame) -> float:
        """评估风险分数"""
        try:
            if len(data) < 20:
                return 0.5  # 数据不足，中等风险

            # 计算波动率
            returns = data["close"].pct_change().dropna()
            volatility = returns.std() * np.sqrt(252)  # 年化波动率

            # 计算最大回撤
            cumulative = (1 + returns).cumprod()
            running_max = cumulative.expanding().max()
            drawdown = (cumulative - running_max) / running_max
            max_drawdown = abs(drawdown.min())

            # 风险评分 (0-1, 越高风险越大)
            vol_score = min(volatility / 0.5, 1.0)  # 50%年化波动率为满分
            dd_score = min(max_drawdown / 0.3, 1.0)  # 30%最大回撤为满分

            risk_score = (vol_score + dd_score) / 2

            return risk_score

        except Exception as e:
            logger.error(f"评估风险时发生错误: {e}")
            return 0.5

    def _combine_signals(self, signals: dict[str, float], risk_score: float) -> dict[str, Any]:
        """组合信号生成最终决策"""
        try:
            # 计算信号强度
            signal_strength = 0.0
            signal_count = 0

            for signal_name, signal_value in signals.items():
                if signal_name in ["ma_signal", "rsi_signal"]:
                    signal_strength += signal_value
                    signal_count += 1
                elif signal_name == "volume_signal":
                    signal_strength += signal_value * 0.5  # 成交量信号权重较低

            if signal_count > 0:
                avg_signal = signal_strength / signal_count
            else:
                avg_signal = 0.0

            # 根据风险调整信号
            risk_adjusted_signal = avg_signal * (1 - risk_score * 0.5)

            # 生成最终决策
            if risk_adjusted_signal > 0.3:
                action = "buy"
                position = min(self.position_size * abs(risk_adjusted_signal), self.position_size)
            elif risk_adjusted_signal < -0.3:
                action = "sell"
                position = -min(self.position_size * abs(risk_adjusted_signal), self.position_size)
            else:
                action = "hold"
                position = 0.0

            # 计算信心度
            confidence = min(abs(risk_adjusted_signal), 1.0)

            return {
                "action": action,
                "position": position,
                "confidence": confidence,
                "risk_score": risk_score,
                "signals": signals,
                "signal_strength": signal_strength,
            }

        except Exception as e:
            logger.error(f"组合信号时发生错误: {e}")
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.short_term_days = self.config.get("short_term_days", self.short_term_days)
        self.risk_threshold = self.config.get("risk_threshold", self.risk_threshold)
        self.position_size = self.config.get("position_size", self.position_size)

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取策略状态"""
        return {
            "strategy_name": "TraderStable",
            "config": self.config,
            "short_term_days": self.short_term_days,
            "risk_threshold": self.risk_threshold,
            "position_size": self.position_size,
        }


def create_trader_stable(config: dict[str, Any] | None = None) -> TraderStable:
    """
    创建稳定交易者策略实例

    Args:
        config: 配置参数

    Returns:
        TraderStable实例
    """
    return TraderStable(config)


# 向后兼容性别名
StableTrader = TraderStable
