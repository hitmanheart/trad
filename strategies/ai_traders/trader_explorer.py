#!/usr/bin/env python3
"""
文件路径：strategies/ai_traders/trader_explorer.py
文件名：trader_explorer.py
主要功能/职责：ExplorerTrader（修复探索型交易员）的正式 runtime 兼容壳：
- 严格本地化：只消费传入的本地 OHLCV（DataFrame），不触网取数；
- 严格确定性：同输入必须产出同输出；
- A 股 long-only：空仓时只返回 buy/hold；已持仓时允许给出 hold/sell（减仓/清仓）语义。

说明（重要）：
- 当前正式 trader 主脑已迁到 `RL incumbent serving -> team fusion -> final plan` 主链；
- 本文件里保留的确定性 `generate_signals(...)` 只用于历史兼容、局部诊断、最小本地闭环与测试，
  不进入 explorer 今日正式生产决策路径；
- 若未来继续清理 legacy 规则壳，必须先保证 RL 指纹落盘与正式回放证据完整。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex

import pandas as pd

from strategies.ai_traders.trader_runtime_base import TraderRuntimeBase
from strategies.ai_traders.trader_runtime_contracts import JsonDict, TraderSignalPayload
from zinfra.logging import get_logger

logger = get_logger(__name__)
TRADER_EXPLORER_NUMERIC_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
)
TRADER_EXPLORER_READONLY_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    OverflowError,
)


def _safe_float(v: object, default: float = 0.0) -> float:
    if not isinstance(v, (str, bytes, SupportsFloat, SupportsIndex)):
        return float(default)
    try:
        x = float(v)
        if x != x:  # NaN
            return float(default)
        return x
    except TRADER_EXPLORER_NUMERIC_EXCEPTIONS:
        return float(default)


def _explorer_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame | None:
    if df is None or getattr(df, "empty", True):
        return None
    if "close" not in df.columns:
        return None
    out = df.copy()
    try:
        out = out.sort_index()
    except TRADER_EXPLORER_READONLY_EXCEPTIONS:
        pass
    try:
        out["close"] = pd.to_numeric(out["close"], errors="coerce")
    except TRADER_EXPLORER_READONLY_EXCEPTIONS:
        return None
    out = out.dropna(subset=["close"])
    if out.empty:
        return None
    return out


class ExplorerTrader(TraderRuntimeBase):
    """修复探索型交易员（正式 runtime 兼容壳，确定性、仅本地 OHLCV）。

    边界说明：
    - 当前正式 trader 主脑以 `RL incumbent serving` 为准，本类不再代表 explorer 的正式决策脑；
    - 当前正式职责只包括 `generate_signals(...)` 与 `generate_learning_fields(...)` 这组 runtime contract；
    - 自 `2026-04-01` 起，本类不再继承 `BaseEnvTrader`，也不再保留
      `prepare_data / create_environment / train_model` 占位壳；
    - 其中 `generate_signals(...)` 当前只用于历史兼容 / 局部诊断 / 测试闭环，
      不是正式 team plan 主链里的默认主脑。
    - 正式跨年目标持有窗口（供风格理解，不是固定持有规则）：
      `20d > 10d > 5d`，`60d` 做修复续航参考。
    """

    TRADER_TYPE = "explorer"
    SEAT_ID = "explorer"
    PRIMARY_CLASS_NAME = "ExplorerTrader"
    COMPAT_RULE_FIXED_PRESET = True
    LEGACY_RULE_COMPATIBILITY_COUNT = 5
    COMPAT_POSITION_SIZE = 0.12
    COMPAT_SHORT_WINDOW = 5
    COMPAT_MID_WINDOW = 20
    COMPAT_LONG_WINDOW = 60
    COMPAT_VOLUME_WINDOW = 20
    COMPAT_BUY_THRESHOLD = 0.03

    def __init__(self, config: Mapping[str, object]):
        super().__init__(config)
        self.position_size = _safe_float(self.COMPAT_POSITION_SIZE, 0.12)
        self.short_window = int(self.COMPAT_SHORT_WINDOW)
        self.mid_window = int(self.COMPAT_MID_WINDOW)
        self.long_window = int(self.COMPAT_LONG_WINDOW)
        self.volume_window = int(self.COMPAT_VOLUME_WINDOW)
        # 默认阈值偏“容易触发一点”，否则在 A 股日频下 5 日窗口过于苛刻容易长期全空，
        # 导致 explorer 永远退化为 b1_scores fallback。
        self.buy_threshold = _safe_float(self.COMPAT_BUY_THRESHOLD, 0.03)

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: object) -> TraderSignalPayload:
        """生成单标的确定性兼容决策。

        说明：
        - 这里保留的是 explorer 的本地确定性兼容壳，只用于历史兼容、局部排障与测试；
        - 当前正式 team plan 主链默认由 RL serving 先产出 trader 建议，再进入 team fusion。
        """
        raw_portfolio_context = kwargs.get("portfolio_context")
        portfolio_context = _explorer_dict(raw_portfolio_context)
        current_symbol_position = self._extract_current_symbol_position(portfolio_context)
        df = _normalize_ohlcv(ohlcv)
        if df is None:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reason": "invalid_ohlcv"}

        close = df["close"]
        if len(close) < max(self.short_window + 1, 6):
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reason": "insufficient_history",
                "n": int(len(close)),
            }

        signal_context = self._build_explorer_signal_context(df)
        if self._has_current_position(current_symbol_position):
            held_signal_context = self._build_explorer_held_signal_context(
                signal_context=signal_context,
                portfolio_context=portfolio_context,
                current_symbol_position=current_symbol_position,
            )
            reduce_or_exit_signal = self._build_explorer_reduce_or_exit_signal(
                held_signal_context=held_signal_context,
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
            )
            if reduce_or_exit_signal is not None:
                return reduce_or_exit_signal

            held_add_signal = self._build_explorer_held_add_signal(
                held_signal_context=held_signal_context,
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
            )
            if held_add_signal is not None:
                return held_add_signal

            return self._build_explorer_held_keep_signal(
                held_signal_context=held_signal_context,
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
            )

        return self._build_explorer_buy_side_signal(
            signal_context=signal_context,
            portfolio_context=portfolio_context,
        )

    @staticmethod
    def _window_return(close: pd.Series, window: int) -> float:
        w = int(max(1, window))
        if len(close) <= w:
            return 0.0
        p0 = _safe_float(close.iloc[-(w + 1)], 0.0)
        p1 = _safe_float(close.iloc[-1], 0.0)
        if p0 <= 0.0:
            return 0.0
        return (p1 / p0) - 1.0

    def _volume_ratio(self, df: pd.DataFrame) -> float | None:
        if "volume" not in df.columns:
            return None
        try:
            vol_series = pd.to_numeric(df["volume"], errors="coerce").dropna()
            if len(vol_series) < 2:
                return None
            v_last = _safe_float(vol_series.iloc[-1], 0.0)
            base = vol_series.iloc[-min(len(vol_series), self.volume_window) :]
            v_avg = _safe_float(base.mean(), 0.0)
            return float(v_last / v_avg) if v_avg > 0.0 else None
        except TRADER_EXPLORER_READONLY_EXCEPTIONS:
            return None

    def _build_explorer_signal_context(self, df: pd.DataFrame) -> JsonDict:
        close = df["close"]
        r_short = self._window_return(close, self.short_window)
        r_mid = self._window_return(close, self.mid_window)
        r_long = self._window_return(close, self.long_window)
        rets = close.pct_change().dropna()
        vol = 0.0
        if not rets.empty:
            tail = rets.iloc[-min(len(rets), 20) :]
            try:
                vol = float(tail.std(ddof=0) or 0.0)
            except TRADER_EXPLORER_NUMERIC_EXCEPTIONS:
                vol = 0.0
        volume_ratio = self._volume_ratio(df)
        bonus = 1.0 + max(0.0, min(2.0, float(volume_ratio) - 1.0)) if volume_ratio is not None else 1.0
        penalty = 1.0 + min(2.0, float(vol) * 10.0) if vol > 0.0 else 1.0
        strength = max(0.0, float(r_short)) * float(bonus) / float(penalty)
        last_price = _safe_float(close.iloc[-1], 0.0)
        short_ma = _safe_float(close.rolling(window=min(max(2, self.short_window), len(close))).mean().iloc[-1], last_price)
        last_vs_short_ma = float(last_price - short_ma)
        raw = {
            "r_short": float(r_short),
            "r_mid": float(r_mid),
            "r_long": float(r_long),
            "vol": float(vol),
            "volume_ratio": volume_ratio,
            "strength": float(strength),
            "last_vs_short_ma": float(last_vs_short_ma),
        }
        return {
            "r_short": r_short,
            "r_mid": r_mid,
            "r_long": r_long,
            "vol": vol,
            "strength": strength,
            "last_price": last_price,
            "short_ma": short_ma,
            "last_vs_short_ma": last_vs_short_ma,
            "raw": raw,
        }

    def _build_explorer_held_signal_context(
        self,
        *,
        signal_context: Mapping[str, object],
        portfolio_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
    ) -> JsonDict:
        strength = _safe_float(signal_context.get("strength"))
        r_short = _safe_float(signal_context.get("r_short"))
        r_mid = _safe_float(signal_context.get("r_mid"))
        last_price = _safe_float(signal_context.get("last_price"))
        last_vs_short_ma = _safe_float(signal_context.get("last_vs_short_ma"))
        held_context = self._build_held_position_context(
            portfolio_context=portfolio_context,
            last_price=last_price,
        )
        current_position_ratio = _safe_float(held_context.get("current_position_ratio"))
        anomaly_fade = bool(strength < float(self.buy_threshold) * 0.75)
        weakening = bool(r_short <= 0.0 or r_mid < 0.0 or last_vs_short_ma < 0.0 or anomaly_fade)
        seat_state = _explorer_dict(held_context.get("seat_state"))
        seat_budget = self._build_held_add_budget_context(
            current_position_ratio=current_position_ratio,
            current_symbol_position=current_symbol_position,
            seat_state=seat_state,
            last_price=last_price,
        )
        desired_target = float(min(1.0, max(current_position_ratio + 0.03, current_position_ratio)))
        capped_target = float(
            self._cap_held_add_target(
                desired_target=desired_target,
                current_position_ratio=current_position_ratio,
                budget_context=seat_budget,
            )
        )
        return {
            **signal_context,
            "sellable_shares": _safe_float(held_context.get("sellable_shares")),
            "locked_shares_today": _safe_float(held_context.get("locked_shares_today")),
            "avg_cost": _safe_float(held_context.get("avg_cost")),
            "current_position_ratio": current_position_ratio,
            "anomaly_fade": anomaly_fade,
            "weakening": weakening,
            "severe_exit": bool(
                r_short <= -0.03
                or r_mid <= -0.04
                or last_vs_short_ma < -(max(0.01, last_price) * 0.02)
                or (anomaly_fade and r_short <= -0.01)
            ),
            "sell_conf": float(min(1.0, max(0.0, abs(min(0.0, r_short)) * 6.0 + abs(min(0.0, r_mid)) * 3.0 + (0.20 if anomaly_fade else 0.0)))),
            "reduce_target": float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01, self.position_size))),
            "seat_budget": seat_budget,
            "approved_buying_power": _safe_float(seat_budget.get("approved_buying_power")),
            "deployable_cash": _safe_float(seat_budget.get("deployable_cash")),
            "capped_target": capped_target,
            "add_conf": float(max(0.35, min(0.85, 0.45 + max(0.0, strength - float(self.buy_threshold)) * 4.0))),
        }

    @staticmethod
    def _explorer_metric_items(held_signal_context: Mapping[str, object]) -> list[tuple[str, object, str | None]]:
        return [
            ("r_short", _safe_float(held_signal_context.get("r_short")), ".4f"),
            ("r_mid", _safe_float(held_signal_context.get("r_mid")), ".4f"),
            ("r_long", _safe_float(held_signal_context.get("r_long")), ".4f"),
            ("strength", _safe_float(held_signal_context.get("strength")), ".4f"),
            ("last_vs_ma_short", _safe_float(held_signal_context.get("last_vs_short_ma")), ".4f"),
        ]

    def _build_explorer_reduce_or_exit_signal(
        self,
        *,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload | None:
        sellable_shares = _safe_float(held_signal_context.get("sellable_shares"))
        locked_shares_today = _safe_float(held_signal_context.get("locked_shares_today"))
        current_position_ratio = _safe_float(held_signal_context.get("current_position_ratio"))
        reduce_target = _safe_float(held_signal_context.get("reduce_target"))
        avg_cost = _safe_float(held_signal_context.get("avg_cost"))
        sell_conf = _safe_float(held_signal_context.get("sell_conf"))
        if not (sellable_shares > 0.0 and bool(held_signal_context.get("weakening"))):
            return None

        reason = "anomaly_exit"
        if not bool(held_signal_context.get("severe_exit")) and reduce_target > 0.0:
            reason = "anomaly_reduce"
            reasoning_snapshot = self._build_held_reasoning_snapshot(
                "held_reduce_minimal",
                metric_items=self._explorer_metric_items(held_signal_context),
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
                source="explorer.generate_signals",
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
                reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                reasoning_snapshot=reasoning_snapshot,
                extra_fields={"raw": held_signal_context.get("raw"), "reason": reason},
            )

        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_exit_minimal",
            metric_items=self._explorer_metric_items(held_signal_context),
            sellable_shares=sellable_shares,
            locked_shares_today=locked_shares_today,
            current_position_ratio=current_position_ratio,
            avg_cost=avg_cost,
        )
        return self._build_held_exit_signal(
            confidence=float(max(0.35, sell_conf)),
            source="explorer.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"raw": held_signal_context.get("raw"), "reason": reason},
        )

    def _build_explorer_held_add_signal(
        self,
        *,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload | None:
        current_position_ratio = _safe_float(held_signal_context.get("current_position_ratio"))
        capped_target = _safe_float(held_signal_context.get("capped_target"))
        seat_budget = _explorer_dict(held_signal_context.get("seat_budget"))
        if not (
            self._experiment_enabled(portfolio_context, "explorer_held_add")
            and not bool(held_signal_context.get("weakening"))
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
            metric_items=[*self._explorer_metric_items(held_signal_context), ("experiment", "explorer_held_add", None)],
            sellable_shares=_safe_float(held_signal_context.get("sellable_shares")),
            locked_shares_today=_safe_float(held_signal_context.get("locked_shares_today")),
            current_position_ratio=current_position_ratio,
            target_label="desired_target",
            target_position=capped_target,
            avg_cost=_safe_float(held_signal_context.get("avg_cost")),
            approved_buying_power=_safe_float(held_signal_context.get("approved_buying_power")),
            deployable_cash=_safe_float(held_signal_context.get("deployable_cash")),
        )
        return self._build_held_add_signal(
            position=capped_target,
            confidence=_safe_float(held_signal_context.get("add_conf")),
            source="explorer.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"raw": held_signal_context.get("raw"), "reason": "anomaly_held_add_experiment"},
        )

    def _build_explorer_held_keep_signal(
        self,
        *,
        held_signal_context: Mapping[str, object],
        current_symbol_position: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload:
        current_position_ratio = _safe_float(held_signal_context.get("current_position_ratio"))
        reasoning_snapshot = self._build_held_reasoning_snapshot(
            "held_keep_minimal",
            metric_items=self._explorer_metric_items(held_signal_context),
            sellable_shares=_safe_float(held_signal_context.get("sellable_shares")),
            locked_shares_today=_safe_float(held_signal_context.get("locked_shares_today")),
            current_position_ratio=current_position_ratio,
            avg_cost=_safe_float(held_signal_context.get("avg_cost")),
        )
        return self._build_held_keep_signal(
            confidence=0.5,
            current_position_ratio=current_position_ratio,
            source="explorer.generate_signals",
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
            reasoning_snapshot=reasoning_snapshot,
            extra_fields={"raw": held_signal_context.get("raw"), "reason": "anomaly_keep"},
        )

    def _build_explorer_buy_side_signal(
        self,
        *,
        signal_context: Mapping[str, object],
        portfolio_context: Mapping[str, object],
    ) -> TraderSignalPayload:
        r_short = _safe_float(signal_context.get("r_short"))
        r_mid = _safe_float(signal_context.get("r_mid"))
        strength = _safe_float(signal_context.get("strength"))
        raw = _explorer_dict(signal_context.get("raw"))
        if r_short <= 0.0:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": raw, "reason": "negative_short_return"}
        if r_mid < -0.05:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": raw, "reason": "mid_trend_too_weak"}
        if strength < float(self.buy_threshold):
            conf = max(0.0, min(1.0, strength / float(self.buy_threshold)))
            return {"action": "hold", "position": 0.0, "confidence": float(conf), "raw": raw, "reason": "below_threshold"}

        pos = max(0.0, min(1.0, float(self.position_size)))
        conf = max(0.0, min(1.0, 0.5 + min(0.5, (strength - float(self.buy_threshold)) * 5.0)))
        return self._apply_buy_side_signal(
            {"action": "buy", "position": float(pos), "confidence": float(conf), "raw": raw, "reason": "anomaly_buy", "source": "explorer.generate_signals"},
            portfolio_context=portfolio_context,
        )
