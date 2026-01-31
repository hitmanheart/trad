"""OpportunisticTrader simplified implementation for training/eval contracts."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class OpportunisticTrader:
    """轻量级机会型交易员实现，保证训练/预测/评估契约可用。"""

    def __init__(self, config: dict[str, Any] | None = None, data_loader: Any | None = None, **kwargs: Any):
        cfg = config or {}
        self.config = cfg
        self.trader_id = cfg.get("trader_id", self.__class__.__name__)
        self.version = cfg.get("version", "1.0.0")
        self.model = None
        self.is_trained = False
        self.training_engine = None
        self._data_loader = data_loader
        try:
            self.position_size = float(cfg.get("position_size", 0.1) or 0.1)
        except Exception:
            self.position_size = 0.1
        self.position_size = float(max(0.0, min(1.0, self.position_size)))

        # 契约期望的占位属性
        self.metadata = kwargs.get("metadata", {})
        self.model_version = kwargs.get("model_version", self.version)
        self.training_history = kwargs.get("training_history", [])
        self.risk_manager = kwargs.get("risk_manager")
        self.portfolio_manager = kwargs.get("portfolio_manager")
        self.performance_metrics: dict[str, Any] = {}
        self.models: dict[str, Any] = {}

    # 数据加载器获取：训练域（strategies.ai_traders）禁止依赖 zinfra/config/trad_data 等基础设施。
    # 规则：必须通过构造参数注入 data_loader；本类不再进行“隐式回退导入”。
    @property
    def data_loader(self):
        if self._data_loader is None:
            raise ValueError(
                "OpportunisticTrader.data_loader 未注入：请在构造时传入 `data_loader=`，"
                "或在调用 `train()`/`predict()` 时显式传入 `data=`。"
            )
        return self._data_loader

    def get_performance_metrics(self) -> dict[str, Any]:
        """返回当前性能指标快照（轻量级契约实现）。

        约束：不触发任何下载/持久化副作用，只返回内存中的 metrics。
        """
        try:
            return dict(self.performance_metrics)
        except Exception:
            return {}

    def log_performance(self, metrics: dict[str, Any] | None = None, **kwargs: Any) -> None:
        """记录/合并性能指标（轻量级契约实现）。

        约束：不依赖外部服务；只更新内存并输出 debug 级日志。
        """
        try:
            if isinstance(metrics, dict) and metrics:
                self.performance_metrics.update(metrics)
            if kwargs:
                self.performance_metrics.update({str(k): v for k, v in kwargs.items()})
        except Exception:
            return
        logger.debug("opportunistic_performance_updated", extra={"metrics": dict(self.performance_metrics)})

    # 训练：记录简单统计，标记训练完成
    def train(self, data: pd.DataFrame | None = None, force_retrain: bool = False, **kwargs: Any) -> None:
        if self.is_trained and not force_retrain:
            return

        df = data if data is not None else None
        if df is None and self._data_loader is not None:
            try:
                df = self._data_loader.load_stock_data()
            except Exception:
                df = None

        if df is None:
            df = pd.DataFrame()

        close_mean = float(df["close"].mean()) if not df.empty and "close" in df.columns else 0.0
        self.model = {"algorithm": self.config.get("model", {}).get("algorithm", "stub"), "close_mean": close_mean}
        self.is_trained = True
        self.training_history.append({"close_mean": close_mean})
        self.performance_metrics["training_duration"] = kwargs.get("training_duration", 0.0)

    # 预测：基于最后一行close变动生成简单动作
    def predict(self, data: pd.DataFrame | None = None, **kwargs: Any):
        if not self.is_trained:
            self.train(data=data, force_retrain=True)

        df = data if data is not None else pd.DataFrame()
        action = 0
        if not df.empty and "close" in df.columns:
            close_series = df["close"].astype(float)
            diff = close_series.diff().iloc[-1] if len(close_series) > 1 else 0.0
            action = int(np.sign(diff))
        return action

    # Production-facing signals (used by trading_plan_generation_service).
    # Keep it deterministic and long-only.
    def generate_signals(self, ohlcv: pd.DataFrame) -> dict[str, Any]:
        a_raw = self.predict(data=ohlcv)
        try:
            a = int(a_raw)
        except Exception:
            a = 0

        try:
            pos_size = float(getattr(self, "position_size", 0.0) or 0.0)
        except Exception:
            pos_size = 0.0
        pos_size = float(max(0.0, min(1.0, pos_size)))

        if a > 0:
            return {
                "action": "buy",
                "position": float(pos_size),
                "confidence": 0.5,
                "raw": a_raw,
                "source": "opportunistic.generate_signals",
            }
        # CN A-stock long-only: negative/zero -> hold (do not emit short/sell here).
        return {
            "action": "hold",
            "position": 0.0,
            "confidence": 0.5,
            "raw": a_raw,
            "source": "opportunistic.generate_signals",
        }

    # 兼容旧接口名
    def generate_trading_signals(self, data: pd.DataFrame | None = None, **kwargs: Any):
        return self.predict(data=data, **kwargs)

    # 评估：返回简单指标字典
    def evaluate(self, data: pd.DataFrame | None = None, n_eval_episodes: int = 1, **kwargs: Any) -> dict[str, Any]:
        if not self.is_trained:
            raise RuntimeError("Model not trained")

        df = data if data is not None else pd.DataFrame()
        avg_close = float(df["close"].mean()) if not df.empty and "close" in df.columns else 0.0
        metrics = {"episodes": n_eval_episodes, "avg_close": avg_close}
        self.performance_metrics.update(metrics)
        return metrics

    # 模型持久化占位
    def save_model(self, path: str | None = None) -> None:
        self.model_version = self.version
        self.models[self.model_version] = self.model

    def load_model(self, path: str | None = None) -> bool:
        if self.models:
            self.model = next(iter(self.models.values()))
            self.is_trained = True
            return True
        return False


__all__ = ["OpportunisticTrader"]
