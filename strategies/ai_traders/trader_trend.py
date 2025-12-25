#!/usr/bin/env python3
"""趋势交易者策略模块"""

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class TraderTrend:
    """趋势交易者策略类"""

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化趋势交易者策略

        Args:
            config: 配置参数

        """
        self.config = config or {}
        self.trend_window = self.config.get("trend_window", 20)
        self.momentum_threshold = self.config.get("momentum_threshold", 0.02)
        self.position_size = self.config.get("position_size", 0.15)

        logger.info(f"趋势交易者策略初始化完成，趋势窗口: {self.trend_window}天")

    def generate_signals(self, data: pd.DataFrame) -> dict[str, Any]:
        """生成交易信号

        Args:
            data: 市场数据

        Returns:
            交易信号字典

        """
        try:
            if data.empty or len(data) < self.trend_window:
                return {"action": "hold", "position": 0.0, "confidence": 0.0}

            # 计算趋势指标
            trend_signals = self._calculate_trend_signals(data)

            # 计算动量指标
            momentum_signals = self._calculate_momentum_signals(data)

            # 生成最终信号
            final_signal = self._combine_signals(trend_signals, momentum_signals)

            return final_signal

        except Exception as e:
            logger.error(f"生成交易信号时发生错误: {e}")
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def _calculate_trend_signals(self, data: pd.DataFrame) -> dict[str, float]:
        """计算趋势信号"""
        signals = {}

        try:
            # 移动平均线趋势
            if len(data) >= self.trend_window:
                ma_short = data["close"].rolling(window=self.trend_window // 2).mean()
                ma_long = data["close"].rolling(window=self.trend_window).mean()

                current_short = ma_short.iloc[-1]
                current_long = ma_long.iloc[-1]
                prev_short = ma_short.iloc[-2] if len(ma_short) > 1 else current_short
                prev_long = ma_long.iloc[-2] if len(ma_long) > 1 else current_long

                # 趋势方向
                if current_short > current_long and prev_short <= prev_long:
                    signals["ma_trend"] = 1.0  # 上升趋势开始
                elif current_short < current_long and prev_short >= prev_long:
                    signals["ma_trend"] = -1.0  # 下降趋势开始
                elif current_short > current_long:
                    signals["ma_trend"] = 0.5  # 持续上升趋势
                elif current_short < current_long:
                    signals["ma_trend"] = -0.5  # 持续下降趋势
                else:
                    signals["ma_trend"] = 0.0  # 无明确趋势

            # 价格趋势强度
            if len(data) >= 5:
                price_changes = data["close"].pct_change().dropna()
                recent_changes = price_changes.tail(5)

                positive_days = (recent_changes > 0).sum()
                negative_days = (recent_changes < 0).sum()

                if positive_days >= 4:
                    signals["price_trend"] = 1.0  # 强上升趋势
                elif negative_days >= 4:
                    signals["price_trend"] = -1.0  # 强下降趋势
                elif positive_days > negative_days:
                    signals["price_trend"] = 0.5  # 弱上升趋势
                elif negative_days > positive_days:
                    signals["price_trend"] = -0.5  # 弱下降趋势
                else:
                    signals["price_trend"] = 0.0  # 震荡

        except Exception as e:
            logger.error(f"计算趋势信号时发生错误: {e}")
            signals = {"ma_trend": 0.0, "price_trend": 0.0}

        return signals

    def _calculate_momentum_signals(self, data: pd.DataFrame) -> dict[str, float]:
        """计算动量信号"""
        signals = {}

        try:
            # 价格动量
            if len(data) >= 10:
                current_price = data["close"].iloc[-1]
                prev_price = data["close"].iloc[-10]
                momentum = (current_price - prev_price) / prev_price

                if momentum > self.momentum_threshold:
                    signals["price_momentum"] = 1.0  # 强正动量
                elif momentum < -self.momentum_threshold:
                    signals["price_momentum"] = -1.0  # 强负动量
                elif momentum > 0:
                    signals["price_momentum"] = 0.5  # 弱正动量
                elif momentum < 0:
                    signals["price_momentum"] = -0.5  # 弱负动量
                else:
                    signals["price_momentum"] = 0.0

            # 成交量动量
            if len(data) >= 10:
                volume_ma = data["volume"].rolling(window=10).mean()
                current_volume = data["volume"].iloc[-1]
                volume_ratio = (
                    current_volume / volume_ma.iloc[-1] if volume_ma.iloc[-1] > 0 else 1.0
                )

                if volume_ratio > 2.0:
                    signals["volume_momentum"] = 1.0  # 成交量大幅放大
                elif volume_ratio > 1.5:
                    signals["volume_momentum"] = 0.5  # 成交量适度放大
                elif volume_ratio < 0.5:
                    signals["volume_momentum"] = -0.5  # 成交量萎缩
                else:
                    signals["volume_momentum"] = 0.0

            # MACD动量
            if len(data) >= 26:
                macd_line, macd_signal = self._calculate_macd(data["close"])
                if len(macd_line) > 1 and len(macd_signal) > 1:
                    current_macd = macd_line.iloc[-1]
                    current_signal = macd_signal.iloc[-1]
                    prev_macd = macd_line.iloc[-2]
                    prev_signal = macd_signal.iloc[-2]

                    # MACD金叉死叉
                    if current_macd > current_signal and prev_macd <= prev_signal:
                        signals["macd_momentum"] = 1.0  # 金叉
                    elif current_macd < current_signal and prev_macd >= prev_signal:
                        signals["macd_momentum"] = -1.0  # 死叉
                    elif current_macd > current_signal:
                        signals["macd_momentum"] = 0.5  # MACD在信号线上方
                    elif current_macd < current_signal:
                        signals["macd_momentum"] = -0.5  # MACD在信号线下方
                    else:
                        signals["macd_momentum"] = 0.0

        except Exception as e:
            logger.error(f"计算动量信号时发生错误: {e}")
            signals = {"price_momentum": 0.0, "volume_momentum": 0.0, "macd_momentum": 0.0}

        return signals

    def _calculate_macd(
        self,
        prices: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
    ) -> tuple:
        """计算MACD指标"""
        try:
            ema_fast = prices.ewm(span=fast).mean()
            ema_slow = prices.ewm(span=slow).mean()
            macd_line = ema_fast - ema_slow
            macd_signal = macd_line.ewm(span=signal).mean()

            return macd_line, macd_signal

        except Exception as e:
            logger.error(f"计算MACD时发生错误: {e}")
            return pd.Series(dtype=float), pd.Series(dtype=float)

    def _combine_signals(
        self,
        trend_signals: dict[str, float],
        momentum_signals: dict[str, float],
    ) -> dict[str, Any]:
        """组合信号生成最终决策"""
        try:
            # 计算趋势强度
            trend_strength = 0.0
            trend_count = 0

            for _, signal_value in trend_signals.items():
                trend_strength += signal_value
                trend_count += 1

            avg_trend = trend_strength / trend_count if trend_count > 0 else 0.0

            # 计算动量强度
            momentum_strength = 0.0
            momentum_count = 0

            for signal_name, signal_value in momentum_signals.items():
                if signal_name == "volume_momentum":
                    momentum_strength += signal_value * 0.3  # 成交量动量权重较低
                else:
                    momentum_strength += signal_value
                    momentum_count += 1

            avg_momentum = momentum_strength / momentum_count if momentum_count > 0 else 0.0

            # 组合信号 (趋势权重70%, 动量权重30%)
            combined_signal = avg_trend * 0.7 + avg_momentum * 0.3

            # 生成最终决策
            if combined_signal > 0.4:
                action = "buy"
                position = min(self.position_size * abs(combined_signal), self.position_size)
            elif combined_signal < -0.4:
                action = "sell"
                position = -min(self.position_size * abs(combined_signal), self.position_size)
            else:
                action = "hold"
                position = 0.0

            # 计算信心度
            confidence = min(abs(combined_signal), 1.0)

            return {
                "action": action,
                "position": position,
                "confidence": confidence,
                "trend_strength": avg_trend,
                "momentum_strength": avg_momentum,
                "combined_signal": combined_signal,
                "trend_signals": trend_signals,
                "momentum_signals": momentum_signals,
            }

        except Exception as e:
            logger.error(f"组合信号时发生错误: {e}")
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.trend_window = self.config.get("trend_window", self.trend_window)
        self.momentum_threshold = self.config.get("momentum_threshold", self.momentum_threshold)
        self.position_size = self.config.get("position_size", self.position_size)

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取策略状态"""
        return {
            "strategy_name": "TraderTrend",
            "config": self.config,
            "trend_window": self.trend_window,
            "momentum_threshold": self.momentum_threshold,
            "position_size": self.position_size,
        }


def create_trader_trend(config: dict[str, Any] | None = None) -> TraderTrend:
    """创建趋势交易者策略实例

    Args:
        config: 配置参数

    Returns:
        TraderTrend实例

    """
    return TraderTrend(config)


# 向后兼容性别名
TrendTrader = TraderTrend
