"""
文件路径：strategies/ai_traders/trader_trend.py
文件名：trader_trend.py
文件职责：实现 trend 正式 trader runtime 的信号生成与学习字段输出。
"""

from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex

import pandas as pd

from strategies.ai_traders.trader_runtime_base import TraderRuntimeBase
from strategies.ai_traders.trader_runtime_contracts import JsonDict, TraderSignalPayload
from zinfra.logging import get_logger

logger = get_logger(__name__)
_TREND_GENERATE_SIGNAL_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    IndexError,
    RuntimeError,
    ZeroDivisionError,
)
_TREND_SIGNAL_CALCULATION_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    IndexError,
    RuntimeError,
    ZeroDivisionError,
)
_TREND_MACD_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    IndexError,
    RuntimeError,
)
_TREND_COMBINE_SIGNAL_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    RuntimeError,
    ZeroDivisionError,
)
_TREND_NUMERIC_CAST_EXCEPTIONS = (TypeError, ValueError, OverflowError)


def _trend_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _trend_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, SupportsFloat, SupportsIndex)):
        return float(default)
    try:
        return float(value)
    except _TREND_NUMERIC_CAST_EXCEPTIONS:
        return float(default)


class TrendTrader(TraderRuntimeBase):
    """趋势交易者策略类。

    边界说明：
    - 当前正式 trader 主脑以 `RL incumbent serving` 为准；
    - 当前正式职责只包括 `generate_signals(...)` 与 `generate_learning_fields(...)` 这组 runtime contract；
    - 其中本类 `generate_signals(...)` 当前更偏历史兼容、局部诊断与测试 fallback，
      不应再被理解成 trend 今日正式赚钱主脑；
    - 本类不承担正式 scheduler / CLI 训练入口职责；
    - `TraderTrend` 仅保留为历史兼容别名，不代表第二套正式 runtime；
    - `training_entry_boundary / formal_training_entrypoint` 仅为状态留痕字段，不代表这里仍承担正式训练主链。
    - 正式跨年目标持有窗口（供风格理解，不是固定持有规则）：
      `20d ~= 10d > 5d`，`60d` 做趋势续航参考。
    """

    TRADER_TYPE = "trend"
    SEAT_ID = "trend"
    PRIMARY_CLASS_NAME = "TrendTrader"
    COMPAT_RULE_FIXED_PRESET = True
    LEGACY_RULE_COMPATIBILITY_COUNT = 3
    COMPAT_TREND_WINDOW = 20
    COMPAT_MOMENTUM_THRESHOLD = 0.02
    COMPAT_POSITION_SIZE = 0.15

    def __init__(self, config: Mapping[str, object] | None = None):
        """初始化趋势交易者策略

        Args:
            config: 配置参数

        """
        super().__init__(config)
        self.trend_window = int(self.COMPAT_TREND_WINDOW)
        self.momentum_threshold = float(self.COMPAT_MOMENTUM_THRESHOLD)
        self.position_size = float(self.COMPAT_POSITION_SIZE)

        logger.info("趋势交易者策略初始化完成，趋势窗口: %s天", self.trend_window)

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: object) -> TraderSignalPayload:
        """生成交易信号（兼容壳）

        Args:
            ohlcv: 市场 OHLCV 数据

        Returns:
            交易信号字典

        说明：
            - 当前实现只用于历史兼容、局部诊断与测试闭环；
            - 不进入 trend 今日正式生产决策路径。

        """
        raw_portfolio_context = kwargs.get("portfolio_context")
        portfolio_context = _trend_dict(raw_portfolio_context)
        try:
            if ohlcv.empty or len(ohlcv) < self.trend_window:
                return {"action": "hold", "position": 0.0, "confidence": 0.0}

            final_signal = self._build_trend_combined_signal(ohlcv)
            current_symbol_position = self._extract_current_symbol_position(portfolio_context)
            if not self._has_current_position(current_symbol_position):
                return self._build_trend_buy_side_signal(final_signal, portfolio_context=portfolio_context)

            held_signal_context = self._build_trend_held_signal_context(
                ohlcv=ohlcv,
                final_signal=final_signal,
                portfolio_context=portfolio_context,
                current_symbol_position=current_symbol_position,
            )
            reduce_or_exit_signal = self._build_trend_reduce_or_exit_signal(
                final_signal=final_signal,
                held_signal_context=held_signal_context,
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
            )
            if reduce_or_exit_signal is not None:
                return reduce_or_exit_signal

            held_add_signal = self._build_trend_held_add_signal(
                final_signal=final_signal,
                held_signal_context=held_signal_context,
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
            )
            if held_add_signal is not None:
                return held_add_signal

            return self._build_trend_held_keep_signal(
                final_signal=final_signal,
                held_signal_context=held_signal_context,
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
            )

        except _TREND_GENERATE_SIGNAL_EXCEPTIONS as e:
            logger.error("生成交易信号时发生错误: %s", e)
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def _build_trend_combined_signal(self, ohlcv: pd.DataFrame) -> TraderSignalPayload:
        trend_signals = self._calculate_trend_signals(ohlcv)
        momentum_signals = self._calculate_momentum_signals(ohlcv)
        return self._combine_signals(trend_signals, momentum_signals)

    def _build_trend_buy_side_signal(
        self,
        final_signal: TraderSignalPayload,
        *,
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload:
        buy_signal = dict(final_signal)
        buy_signal["source"] = "trend.generate_signals"
        return self._apply_buy_side_signal(buy_signal, portfolio_context=portfolio_context)

    def _build_trend_held_signal_context(
        self,
        *,
        ohlcv: pd.DataFrame,
        final_signal: TraderSignalPayload,
        portfolio_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
    ) -> JsonDict:
        last_price = float(ohlcv["close"].iloc[-1])
        ma_long = float(ohlcv["close"].rolling(window=self.trend_window).mean().iloc[-1])
        trend_gap = float(max(0.0, (ma_long - last_price) / ma_long)) if ma_long > 0.0 else 0.0
        held_context = self._build_held_position_context(
            portfolio_context=portfolio_context,
            last_price=last_price,
        )
        current_position_ratio = _trend_float(held_context.get("current_position_ratio"))
        seat_state = _trend_dict(held_context.get("seat_state"))
        seat_budget = self._build_held_add_budget_context(
            current_position_ratio=current_position_ratio,
            current_symbol_position=current_symbol_position,
            seat_state=seat_state,
            last_price=last_price,
        )
        combined_signal = _trend_float(final_signal.get("combined_signal"))
        trend_strength = _trend_float(final_signal.get("trend_strength"))
        momentum_strength = _trend_float(final_signal.get("momentum_strength"))
        base_target = float(min(0.15, max(0.08, float(self.position_size))))
        add_step = float(min(0.025, max(0.01, base_target * 0.20)))
        desired_add_target = float(min(base_target, current_position_ratio + add_step))
        capped_add_target = float(
            self._cap_held_add_target(
                desired_target=desired_add_target,
                current_position_ratio=float(current_position_ratio),
                budget_context=seat_budget,
            )
        )
        return {
            "last_price": last_price,
            "trend_gap": trend_gap,
            "sellable_shares": _trend_float(held_context.get("sellable_shares")),
            "locked_shares_today": _trend_float(held_context.get("locked_shares_today")),
            "avg_cost": _trend_float(held_context.get("avg_cost")),
            "current_position_ratio": current_position_ratio,
            "seat_budget": seat_budget,
            "approved_buying_power": _trend_float(seat_budget.get("approved_buying_power")),
            "deployable_cash": _trend_float(seat_budget.get("deployable_cash")),
            "combined_signal": combined_signal,
            "trend_strength": trend_strength,
            "momentum_strength": momentum_strength,
            "weakening": bool(combined_signal < -0.4 or trend_strength < -0.25 or momentum_strength < -0.25 or trend_gap > 0.0),
            "severe_exit": bool(combined_signal <= -0.75 or (trend_strength <= -0.5 and momentum_strength <= -0.4) or trend_gap >= 0.025),
            "sell_conf": float(min(1.0, max(0.0, abs(combined_signal) * 0.9 + trend_gap * 6.0))),
            "reduce_target": float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01, self.position_size))),
            "base_target": base_target,
            "capped_add_target": capped_add_target,
            "add_conf": float(min(1.0, max(0.0, combined_signal * 0.8 + trend_strength * 0.7 + momentum_strength * 0.5))),
        }

    @staticmethod
    def _trend_metric_items(held_signal_context: Mapping[str, object]) -> list[tuple[str, object, str | None]]:
        return [
            ("combined_signal", _trend_float(held_signal_context.get("combined_signal")), ".4f"),
            ("trend_strength", _trend_float(held_signal_context.get("trend_strength")), ".4f"),
            ("momentum_strength", _trend_float(held_signal_context.get("momentum_strength")), ".4f"),
            ("trend_gap", _trend_float(held_signal_context.get("trend_gap")), ".4f"),
        ]

    def _build_trend_reduce_or_exit_signal(
        self,
        *,
        final_signal: TraderSignalPayload,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload | None:
        sellable_shares = _trend_float(held_signal_context.get("sellable_shares"))
        locked_shares_today = _trend_float(held_signal_context.get("locked_shares_today"))
        current_position_ratio = _trend_float(held_signal_context.get("current_position_ratio"))
        reduce_target = _trend_float(held_signal_context.get("reduce_target"))
        avg_cost = _trend_float(held_signal_context.get("avg_cost"))
        sell_conf = _trend_float(held_signal_context.get("sell_conf"))
        if sellable_shares <= 0.0 or not bool(held_signal_context.get("weakening")):
            return None

        if not bool(held_signal_context.get("severe_exit")) and reduce_target > 0.0:
            reasoning_snapshot = self._build_held_reasoning_snapshot(
                "held_reduce_minimal",
                metric_items=self._trend_metric_items(held_signal_context),
                sellable_shares=sellable_shares,
                locked_shares_today=locked_shares_today,
                current_position_ratio=current_position_ratio,
                target_label="reduce_target",
                target_position=reduce_target,
                avg_cost=avg_cost,
            )
            return self._build_held_reduce_signal(
                position=reduce_target,
                confidence=float(max(0.30, sell_conf)),
                source="trend.generate_signals",
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
                reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                reasoning_snapshot=reasoning_snapshot,
                extra_fields=dict(final_signal),
            )

        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_exit_minimal",
            metric_items=self._trend_metric_items(held_signal_context),
            sellable_shares=sellable_shares,
            locked_shares_today=locked_shares_today,
            current_position_ratio=current_position_ratio,
            avg_cost=avg_cost,
        )
        return self._build_held_exit_signal(
            confidence=float(max(0.35, sell_conf)),
            source="trend.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields=dict(final_signal),
        )

    def _build_trend_held_add_signal(
        self,
        *,
        final_signal: TraderSignalPayload,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload | None:
        trend_gap = _trend_float(held_signal_context.get("trend_gap"))
        combined_signal = _trend_float(held_signal_context.get("combined_signal"))
        trend_strength = _trend_float(held_signal_context.get("trend_strength"))
        momentum_strength = _trend_float(held_signal_context.get("momentum_strength"))
        current_position_ratio = _trend_float(held_signal_context.get("current_position_ratio"))
        base_target = _trend_float(held_signal_context.get("base_target"))
        capped_add_target = _trend_float(held_signal_context.get("capped_add_target"))
        seat_budget = _trend_dict(held_signal_context.get("seat_budget"))
        if not (
            trend_gap <= 0.0
            and combined_signal >= 0.35
            and trend_strength >= 0.12
            and momentum_strength >= 0.08
            and self._has_held_add_budget(
                budget_context=seat_budget,
                current_position_ratio=current_position_ratio,
            )
            and current_position_ratio <= base_target * 0.75
            and self._min_increment_satisfied(
                target_position=capped_add_target,
                current_position_ratio=current_position_ratio,
                min_increment=0.01,
            )
        ):
            return None

        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_add_minimal",
            metric_items=self._trend_metric_items(held_signal_context),
            sellable_shares=_trend_float(held_signal_context.get("sellable_shares")),
            locked_shares_today=_trend_float(held_signal_context.get("locked_shares_today")),
            current_position_ratio=current_position_ratio,
            target_label="desired_target",
            target_position=capped_add_target,
            avg_cost=_trend_float(held_signal_context.get("avg_cost")),
            approved_buying_power=_trend_float(held_signal_context.get("approved_buying_power")),
            deployable_cash=_trend_float(held_signal_context.get("deployable_cash")),
        )
        return self._build_held_add_signal(
            position=capped_add_target,
            confidence=float(max(0.35, _trend_float(held_signal_context.get("add_conf")))),
            source="trend.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"last_price": _trend_float(held_signal_context.get("last_price"))},
        )

    def _build_trend_held_keep_signal(
        self,
        *,
        final_signal: TraderSignalPayload,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload:
        current_position_ratio = _trend_float(held_signal_context.get("current_position_ratio"))
        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_keep_minimal",
            metric_items=[
                ("combined_signal", _trend_float(held_signal_context.get("combined_signal")), ".4f"),
                ("trend_strength", _trend_float(held_signal_context.get("trend_strength")), ".4f"),
                ("momentum_strength", _trend_float(held_signal_context.get("momentum_strength")), ".4f"),
            ],
            sellable_shares=_trend_float(held_signal_context.get("sellable_shares")),
            locked_shares_today=_trend_float(held_signal_context.get("locked_shares_today")),
            current_position_ratio=current_position_ratio,
            avg_cost=_trend_float(held_signal_context.get("avg_cost")),
        )
        return self._build_held_keep_signal(
            confidence=float(max(_trend_float(final_signal.get("confidence")), 0.30)),
            current_position_ratio=current_position_ratio,
            source="trend.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields=dict(final_signal),
        )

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

        except _TREND_SIGNAL_CALCULATION_EXCEPTIONS as e:
            logger.error("计算趋势信号时发生错误: %s", e)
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

        except _TREND_SIGNAL_CALCULATION_EXCEPTIONS as e:
            logger.error("计算动量信号时发生错误: %s", e)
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

        except _TREND_MACD_EXCEPTIONS as e:
            logger.error("计算MACD时发生错误: %s", e)
            return pd.Series(dtype=float), pd.Series(dtype=float)

    def _combine_signals(
        self,
        trend_signals: dict[str, float],
        momentum_signals: dict[str, float],
    ) -> TraderSignalPayload:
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

        except _TREND_COMBINE_SIGNAL_EXCEPTIONS as e:
            logger.error("组合信号时发生错误: %s", e)
            return {"action": "hold", "position": 0.0, "confidence": 0.0}

    def update_config(self, new_config: Mapping[str, object]) -> None:
        """更新配置参数。

        说明：
        - 历史兼容规则壳的核心 preset 已固定，不再接受运行时改写；
        - 这里只保留非规则元信息的兼容更新能力。
        """
        self.config.update(new_config)
        self.trend_window = int(self.COMPAT_TREND_WINDOW)
        self.momentum_threshold = float(self.COMPAT_MOMENTUM_THRESHOLD)
        self.position_size = float(self.COMPAT_POSITION_SIZE)

        logger.info("配置已更新: %s", new_config)

def create_trader_trend(config: Mapping[str, object] | None = None) -> TrendTrader:
    """创建趋势交易者策略实例

    Args:
        config: 配置参数

    Returns:
        TrendTrader实例

    """
    return TrendTrader(config)


# 向后兼容性别名（不是第二套正式 runtime 入口）
TraderTrend = TrendTrader
