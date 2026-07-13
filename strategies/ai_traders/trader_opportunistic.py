"""
文件路径：strategies/ai_traders/trader_opportunistic.py
文件名：trader_opportunistic.py
文件职责：实现 opportunistic 正式 trader runtime 的信号生成与学习字段输出。

边界：
- 正式 runtime 职责只认 `generate_signals(...)` / `generate_learning_fields(...)`；
- 不再保留类内 `train / predict / evaluate / save_model / load_model` 历史训练壳。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex

import pandas as pd

from strategies.ai_traders.trader_runtime_base import TraderRuntimeBase
from strategies.ai_traders.trader_runtime_contracts import JsonDict, TraderSignalPayload

logger = logging.getLogger(__name__)
_OPPORTUNISTIC_POSITION_SIZE_EXCEPTIONS = (TypeError, ValueError)
_OPPORTUNISTIC_METRICS_SNAPSHOT_EXCEPTIONS = (TypeError, ValueError)
_OPPORTUNISTIC_METRICS_UPDATE_EXCEPTIONS = (TypeError, ValueError, AttributeError)
_OPPORTUNISTIC_SIGNAL_CAST_EXCEPTIONS = (TypeError, ValueError)
_OPPORTUNISTIC_HELD_SIGNAL_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    IndexError,
    RuntimeError,
    ZeroDivisionError,
)
_OPPORTUNISTIC_NUMERIC_CAST_EXCEPTIONS = (TypeError, ValueError, OverflowError)


def _opportunistic_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _opportunistic_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, SupportsFloat, SupportsIndex)):
        return float(default)
    try:
        return float(value)
    except _OPPORTUNISTIC_NUMERIC_CAST_EXCEPTIONS:
        return float(default)


class OpportunisticTrader(TraderRuntimeBase):
    """轻量级机会型交易员实现，保证正式 runtime 信号契约可用。

    边界说明：
    - 当前正式 trader 主脑以 `RL incumbent serving` 为准；
    - 当前正式职责只包括 `generate_signals(...)` 与 `generate_learning_fields(...)` 这组 runtime contract；
    - 其中本类 `generate_signals(...)` 当前只用于历史兼容、局部诊断与测试闭环，
      不进入 opportunistic 今日正式生产决策路径；
    - 不再保留类内 `train / predict / evaluate / save_model / load_model` 历史训练壳，
      避免被误读成正式 scheduler / CLI 训练入口；
    - `training_entry_boundary / formal_training_entrypoint` 字段名保留旧命名，
      只为兼容既有状态摘要与测试留痕。
    - 正式跨年目标持有窗口（供风格理解，不是固定持有规则）：
      `10d > 5d > 20d`。
    """

    TRADER_TYPE = "opportunistic"
    SEAT_ID = "opportunistic"
    PRIMARY_CLASS_NAME = "OpportunisticTrader"
    COMPAT_RULE_FIXED_PRESET = True
    LEGACY_RULE_COMPATIBILITY_COUNT = 1
    COMPAT_POSITION_SIZE = 0.10

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        data_loader: object | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(config)
        self.model = None
        self.is_trained = False
        self._data_loader = data_loader
        try:
            self.position_size = float(self.COMPAT_POSITION_SIZE)
        except _OPPORTUNISTIC_POSITION_SIZE_EXCEPTIONS:
            self.position_size = 0.1
        self.position_size = float(max(0.0, min(1.0, self.position_size)))

        # 契约期望的占位属性
        self.metadata = kwargs.get("metadata", {})
        self.model_version = kwargs.get("model_version", self.version)
        self.training_history = kwargs.get("training_history", [])
        self.risk_manager = kwargs.get("risk_manager")
        self.portfolio_manager = kwargs.get("portfolio_manager")
        self.performance_metrics: JsonDict = {}

    # 数据加载器获取：训练域（strategies.ai_traders）禁止依赖 zinfra/config/trad_data 等基础设施。
    # 规则：必须通过构造参数注入 data_loader；本类不再进行"隐式回退导入"。
    @property
    def data_loader(self) -> object:
        if self._data_loader is None:
            raise ValueError(
                "OpportunisticTrader.data_loader 未注入：请在构造时传入 `data_loader=`，"
                "禁止在 trader 内部隐式回退到基础设施数据加载器。"
            )
        return self._data_loader

    def get_performance_metrics(self) -> JsonDict:
        """返回当前性能指标快照（轻量级契约实现）。

        约束：不触发任何下载/持久化副作用，只返回内存中的 metrics。
        """
        try:
            return dict(self.performance_metrics)
        except _OPPORTUNISTIC_METRICS_SNAPSHOT_EXCEPTIONS:
            return {}

    def log_performance(self, metrics: Mapping[str, object] | None = None, **kwargs: object) -> None:
        """记录/合并性能指标（轻量级契约实现）。

        约束：不依赖外部服务；只更新内存并输出 debug 级日志。
        """
        try:
            if isinstance(metrics, Mapping) and metrics:
                self.performance_metrics.update(metrics)
            if kwargs:
                self.performance_metrics.update({str(k): v for k, v in kwargs.items()})
        except _OPPORTUNISTIC_METRICS_UPDATE_EXCEPTIONS:
            return
        logger.debug("opportunistic_performance_updated", extra={"metrics": dict(self.performance_metrics)})

    def _infer_signal_direction(self, data: pd.DataFrame | None = None) -> int:
        df = data if data is not None else pd.DataFrame()
        if df.empty or "close" not in df.columns:
            return 0
        close_series = df["close"].astype(float)
        diff = float(close_series.diff().iloc[-1]) if len(close_series) > 1 else 0.0
        if diff > 0.0:
            return 1
        if diff < 0.0:
            return -1
        return 0

    # Historical compatibility, local diagnostics, and test signals.
    # The formal TradingPlan path receives opportunistic signals from RL incumbent serving.
    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: object) -> TraderSignalPayload:
        raw_portfolio_context = kwargs.get("portfolio_context")
        portfolio_context = _opportunistic_dict(raw_portfolio_context)
        a_raw = self._infer_signal_direction(ohlcv)
        try:
            a = int(a_raw)
        except _OPPORTUNISTIC_SIGNAL_CAST_EXCEPTIONS:
            a = 0

        pos_size = self._position_size_ratio()
        current_symbol_position = self._extract_current_symbol_position(portfolio_context)
        if self._has_current_position(current_symbol_position) and isinstance(ohlcv, pd.DataFrame) and not ohlcv.empty and "close" in ohlcv.columns:
            try:
                held_signal_context = self._build_opportunistic_held_signal_context(
                    ohlcv=ohlcv,
                    portfolio_context=portfolio_context,
                    current_symbol_position=current_symbol_position,
                    pos_size=pos_size,
                )
                reduce_or_exit_signal = self._build_opportunistic_reduce_or_exit_signal(
                    held_signal_context=held_signal_context,
                    current_symbol_position=current_symbol_position,
                    portfolio_context=portfolio_context,
                    a_raw=a_raw,
                )
                if reduce_or_exit_signal is not None:
                    return reduce_or_exit_signal

                held_add_signal = self._build_opportunistic_held_add_signal(
                    held_signal_context=held_signal_context,
                    current_symbol_position=current_symbol_position,
                    portfolio_context=portfolio_context,
                    a_raw=a_raw,
                )
                if held_add_signal is not None:
                    return held_add_signal

                return self._build_opportunistic_held_keep_signal(
                    held_signal_context=held_signal_context,
                    current_symbol_position=current_symbol_position,
                    portfolio_context=portfolio_context,
                    a_raw=a_raw,
                )
            except _OPPORTUNISTIC_HELD_SIGNAL_EXCEPTIONS:
                pass

        return self._build_opportunistic_buy_side_signal(
            a=a,
            a_raw=a_raw,
            pos_size=pos_size,
            portfolio_context=portfolio_context,
        )

    def _position_size_ratio(self) -> float:
        try:
            pos_size = float(getattr(self, "position_size", 0.0) or 0.0)
        except _OPPORTUNISTIC_POSITION_SIZE_EXCEPTIONS:
            pos_size = 0.0
        return float(max(0.0, min(1.0, pos_size)))

    def _build_opportunistic_held_signal_context(
        self,
        *,
        ohlcv: pd.DataFrame,
        portfolio_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        pos_size: float,
    ) -> JsonDict:
        close = ohlcv["close"].astype(float)
        last_price = float(close.iloc[-1])
        prev_price = float(close.iloc[-2]) if len(close) > 1 else last_price
        short_ma = float(close.rolling(window=min(5, len(close))).mean().iloc[-1])
        lookback_price = float(close.iloc[-4]) if len(close) >= 4 else prev_price
        recent_return_3 = float((last_price - lookback_price) / lookback_price) if lookback_price > 0 else 0.0
        intraday_drop = float((last_price - prev_price) / prev_price) if prev_price > 0 else 0.0
        held_context = self._build_held_position_context(
            portfolio_context=portfolio_context,
            last_price=last_price,
        )
        current_position_ratio = _opportunistic_float(held_context.get("current_position_ratio"))
        seat_state = _opportunistic_dict(held_context.get("seat_state"))
        seat_budget = self._build_held_add_budget_context(
            current_position_ratio=current_position_ratio,
            current_symbol_position=current_symbol_position,
            seat_state=seat_state,
            last_price=last_price,
        )
        desired_target = float(min(1.0, current_position_ratio + 0.03))
        capped_target = float(
            self._cap_held_add_target(
                desired_target=desired_target,
                current_position_ratio=current_position_ratio,
                budget_context=seat_budget,
            )
        )
        weakening = bool(intraday_drop < 0.0 or last_price < short_ma)
        return {
            "last_price": last_price,
            "short_ma": short_ma,
            "intraday_drop": intraday_drop,
            "recent_return_3": recent_return_3,
            "last_vs_ma5": float(last_price - short_ma),
            "sellable_shares": _opportunistic_float(held_context.get("sellable_shares")),
            "locked_shares_today": _opportunistic_float(held_context.get("locked_shares_today")),
            "avg_cost": _opportunistic_float(held_context.get("avg_cost")),
            "current_position_ratio": current_position_ratio,
            "weakening": weakening,
            "severe_exit": bool(recent_return_3 <= -0.06 or intraday_drop <= -0.03 or last_price < short_ma * 0.97),
            "sell_conf": float(min(1.0, max(0.0, abs(min(0.0, intraday_drop)) * 8.0 + abs(min(0.0, recent_return_3)) * 4.0))),
            "reduce_target": float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01, pos_size))),
            "seat_budget": seat_budget,
            "approved_buying_power": _opportunistic_float(seat_budget.get("approved_buying_power")),
            "deployable_cash": _opportunistic_float(seat_budget.get("deployable_cash")),
            "capped_target": capped_target,
            "add_conf": float(min(1.0, max(0.0, recent_return_3 * 6.0 + max(0.0, intraday_drop) * 4.0 + 0.35))),
        }

    @staticmethod
    def _opportunistic_metric_items(held_signal_context: Mapping[str, object]) -> list[tuple[str, object, str | None]]:
        return [
            ("intraday_drop", _opportunistic_float(held_signal_context.get("intraday_drop")), ".4f"),
            ("recent_return_3", _opportunistic_float(held_signal_context.get("recent_return_3")), ".4f"),
            ("last_vs_ma5", _opportunistic_float(held_signal_context.get("last_vs_ma5")), ".4f"),
        ]

    def _build_opportunistic_reduce_or_exit_signal(
        self,
        *,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
        a_raw: int,
    ) -> TraderSignalPayload | None:
        sellable_shares = _opportunistic_float(held_signal_context.get("sellable_shares"))
        locked_shares_today = _opportunistic_float(held_signal_context.get("locked_shares_today"))
        current_position_ratio = _opportunistic_float(held_signal_context.get("current_position_ratio"))
        reduce_target = _opportunistic_float(held_signal_context.get("reduce_target"))
        avg_cost = _opportunistic_float(held_signal_context.get("avg_cost"))
        sell_conf = _opportunistic_float(held_signal_context.get("sell_conf"))
        if not (sellable_shares > 0.0 and bool(held_signal_context.get("weakening"))):
            return None

        if not bool(held_signal_context.get("severe_exit")) and reduce_target > 0.0:
            reasoning_snapshot = self._build_held_reasoning_snapshot(
                "held_reduce_minimal",
                metric_items=self._opportunistic_metric_items(held_signal_context),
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
                source="opportunistic.generate_signals",
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
                reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                reasoning_snapshot=reasoning_snapshot,
                extra_fields={"raw": a_raw},
            )

        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_exit_minimal",
            metric_items=self._opportunistic_metric_items(held_signal_context),
            sellable_shares=sellable_shares,
            locked_shares_today=locked_shares_today,
            current_position_ratio=current_position_ratio,
            avg_cost=avg_cost,
        )
        return self._build_held_exit_signal(
            confidence=float(max(0.35, sell_conf)),
            source="opportunistic.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"raw": a_raw},
        )

    def _build_opportunistic_held_add_signal(
        self,
        *,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
        a_raw: int,
    ) -> TraderSignalPayload | None:
        recent_return_3 = _opportunistic_float(held_signal_context.get("recent_return_3"))
        intraday_drop = _opportunistic_float(held_signal_context.get("intraday_drop"))
        last_price = _opportunistic_float(held_signal_context.get("last_price"))
        short_ma = _opportunistic_float(held_signal_context.get("short_ma"))
        current_position_ratio = _opportunistic_float(held_signal_context.get("current_position_ratio"))
        capped_target = _opportunistic_float(held_signal_context.get("capped_target"))
        seat_budget = _opportunistic_dict(held_signal_context.get("seat_budget"))
        if not (
            self._experiment_enabled(portfolio_context, "opportunistic_held_add")
            and not bool(held_signal_context.get("weakening"))
            and recent_return_3 >= 0.01
            and intraday_drop >= -0.005
            and last_price >= short_ma
            and self._has_held_add_budget(
                budget_context=seat_budget,
                current_position_ratio=current_position_ratio,
            )
            and self._min_increment_satisfied(
                target_position=capped_target,
                current_position_ratio=current_position_ratio,
                min_increment=0.005,
            )
        ):
            return None

        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_add_minimal",
            metric_items=[
                *self._opportunistic_metric_items(held_signal_context),
                ("experiment", "opportunistic_held_add", None),
            ],
            sellable_shares=_opportunistic_float(held_signal_context.get("sellable_shares")),
            locked_shares_today=_opportunistic_float(held_signal_context.get("locked_shares_today")),
            current_position_ratio=current_position_ratio,
            target_label="desired_target",
            target_position=capped_target,
            avg_cost=_opportunistic_float(held_signal_context.get("avg_cost")),
            approved_buying_power=_opportunistic_float(held_signal_context.get("approved_buying_power")),
            deployable_cash=_opportunistic_float(held_signal_context.get("deployable_cash")),
        )
        return self._build_held_add_signal(
            position=capped_target,
            confidence=float(max(0.35, _opportunistic_float(held_signal_context.get("add_conf")))),
            source="opportunistic.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"raw": a_raw, "last_price": last_price},
        )

    def _build_opportunistic_held_keep_signal(
        self,
        *,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
        a_raw: int,
    ) -> TraderSignalPayload:
        current_position_ratio = _opportunistic_float(held_signal_context.get("current_position_ratio"))
        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_keep_minimal",
            metric_items=self._opportunistic_metric_items(held_signal_context),
            sellable_shares=_opportunistic_float(held_signal_context.get("sellable_shares")),
            locked_shares_today=_opportunistic_float(held_signal_context.get("locked_shares_today")),
            current_position_ratio=current_position_ratio,
            avg_cost=_opportunistic_float(held_signal_context.get("avg_cost")),
        )
        return self._build_held_keep_signal(
            confidence=0.5,
            current_position_ratio=current_position_ratio,
            source="opportunistic.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"raw": a_raw},
        )

    def _build_opportunistic_buy_side_signal(
        self,
        *,
        a: int,
        a_raw: int,
        pos_size: float,
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload:
        if a > 0:
            return self._apply_buy_side_signal(
                {
                    "action": "buy",
                    "position": float(pos_size),
                    "confidence": 0.5,
                    "raw": a_raw,
                    "source": "opportunistic.generate_signals",
                },
                portfolio_context=portfolio_context,
            )
        # CN A-stock long-only: negative/zero -> hold (do not emit short/sell here).
        return {
            "action": "hold",
            "position": 0.0,
            "confidence": 0.5,
            "raw": a_raw,
            "source": "opportunistic.generate_signals",
        }

__all__ = ["OpportunisticTrader"]

