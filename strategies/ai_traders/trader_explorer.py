#!/usr/bin/env python3
"""
文件路径：strategies/ai_traders/trader_explorer.py
文件名：trader_explorer.py
主要功能/职责：ExplorerTrader（探索型交易员）的生产化最小实现：
- 严格本地化：只消费传入的本地 OHLCV（DataFrame），不触网取数；
- 严格确定性：同输入必须产出同输出；
- A 股 long-only：只返回 buy/hold（不产生做空语义）。

说明（重要）：
- RL/MoE 的训练/晋升属于独立阶段；在 Phase B3-2 里 ExplorerTrader 先提供一个可回放的
  确定性“异常/机会”信号生成器，用于让团队式主链路端到端可运行、可评估、可演进；
- 若未来要引入 RL，必须先完成“纯本地数据闭环 + shadow 对照证据”，再考虑生产消费。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from strategies.ai_traders.ai_base_trader import BaseEnvTrader

logger = logging.getLogger(__name__)


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
        if x != x:  # NaN
            return float(default)
        return x
    except Exception:
        return float(default)


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame | None:
    if df is None or getattr(df, "empty", True):
        return None
    if "close" not in df.columns:
        return None
    out = df.copy()
    try:
        out = out.sort_index()
    except Exception:
        pass
    try:
        out["close"] = pd.to_numeric(out["close"], errors="coerce")
    except Exception:
        return None
    out = out.dropna(subset=["close"])
    if out.empty:
        return None
    return out


class ExplorerTrader(BaseEnvTrader):
    """探索型交易员（生产化 v0，确定性、仅本地 OHLCV）。"""

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        self.position_size = _safe_float(config.get("position_size", 0.15), 0.15)
        self.short_window = int(config.get("short_window", 5) or 5)
        self.mid_window = int(config.get("mid_window", 20) or 20)
        self.long_window = int(config.get("long_window", 60) or 60)
        self.volume_window = int(config.get("volume_window", 20) or 20)
        # 默认阈值偏“容易触发一点”，否则在 A 股日频下 5 日窗口过于苛刻容易长期全空，
        # 导致 explorer 永远退化为 b1_scores fallback。
        self.buy_threshold = _safe_float(config.get("buy_threshold", 0.03), 0.03)

    # --------------------
    # BaseEnvTrader 抽象方法（生产计划生成阶段不使用，但必须提供实现以允许实例化）
    # --------------------

    def prepare_data(self, **kwargs: Any) -> pd.DataFrame:
        """训练域兼容：ExplorerTrader 的生产化 v0 不在此处拉取数据。

        约束：不得生成随机/模拟数据；若未显式提供 DataFrame，则返回空 DataFrame。
        """
        data = kwargs.get("data")
        if isinstance(data, pd.DataFrame):
            return data
        return pd.DataFrame()

    def create_environment(self, data: pd.DataFrame, **kwargs: Any) -> Any:
        """训练域占位：本阶段不提供 RL 环境。"""
        _ = (data, kwargs)
        raise NotImplementedError("ExplorerTrader v0 does not provide an RL environment")

    def train_model(self, data: pd.DataFrame, **kwargs: Any) -> Any | None:
        """训练域占位：本阶段不提供 RL 训练。"""
        _ = (data, kwargs)
        raise NotImplementedError("ExplorerTrader v0 does not provide RL training")

    def generate_signals(self, ohlcv: pd.DataFrame) -> dict[str, Any]:
        """生成单标的决策（供 team pipeline 批量评估）。"""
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

        def _ret(window: int) -> float:
            w = int(max(1, window))
            if len(close) <= w:
                return 0.0
            p0 = _safe_float(close.iloc[-(w + 1)], 0.0)
            p1 = _safe_float(close.iloc[-1], 0.0)
            if p0 <= 0.0:
                return 0.0
            return (p1 / p0) - 1.0

        r_short = _ret(self.short_window)
        r_mid = _ret(self.mid_window)
        r_long = _ret(self.long_window)

        rets = close.pct_change().dropna()
        vol = 0.0
        if not rets.empty:
            tail = rets.iloc[-min(len(rets), 20) :]
            try:
                vol = float(tail.std(ddof=0) or 0.0)
            except Exception:
                vol = 0.0

        volume_ratio = None
        if "volume" in df.columns:
            try:
                vol_series = pd.to_numeric(df["volume"], errors="coerce").dropna()
                if len(vol_series) >= 2:
                    v_last = _safe_float(vol_series.iloc[-1], 0.0)
                    base = vol_series.iloc[-min(len(vol_series), self.volume_window) :]
                    v_avg = _safe_float(base.mean(), 0.0)
                    if v_avg > 0.0:
                        volume_ratio = v_last / v_avg
            except Exception:
                volume_ratio = None

        bonus = 1.0
        if volume_ratio is not None:
            bonus = 1.0 + max(0.0, min(2.0, float(volume_ratio) - 1.0))

        penalty = 1.0
        if vol > 0.0:
            penalty = 1.0 + min(2.0, float(vol) * 10.0)

        strength = max(0.0, float(r_short)) * float(bonus) / float(penalty)

        raw = {
            "r_short": float(r_short),
            "r_mid": float(r_mid),
            "r_long": float(r_long),
            "vol": float(vol),
            "volume_ratio": volume_ratio,
            "strength": float(strength),
        }

        # A 股 long-only：不做空；短线为负直接 hold
        if r_short <= 0.0:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": raw, "reason": "negative_short_return"}

        # 中线明显走弱时先不追（避免“下跌趋势中的短线反弹”噪音）
        if r_mid < -0.05:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": raw, "reason": "mid_trend_too_weak"}

        # 未达阈值：返回 hold，但给出“接近阈值”的置信度（用于排序/诊断）
        if strength < float(self.buy_threshold):
            conf = max(0.0, min(1.0, strength / float(self.buy_threshold)))
            return {"action": "hold", "position": 0.0, "confidence": float(conf), "raw": raw, "reason": "below_threshold"}

        pos = max(0.0, min(1.0, float(self.position_size)))
        conf = max(0.0, min(1.0, 0.5 + min(0.5, (strength - float(self.buy_threshold)) * 5.0)))
        return {"action": "buy", "position": float(pos), "confidence": float(conf), "raw": raw, "reason": "anomaly_buy"}

    def generate_trading_signals(self, data: pd.DataFrame) -> dict[str, Any]:
        """兼容 BaseEnvTrader.predict：传入 DataFrame 直接返回单次决策。"""
        return self.generate_signals(data)
