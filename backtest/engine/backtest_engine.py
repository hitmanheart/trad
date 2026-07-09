"""
文件路径: backtest/engine/backtest_engine.py
文件名: backtest_engine.py
主要功能/职责: BacktestEngine 兼容入口（唯一真实回测实现委托给 RealDailyBacktestEngine，T+1 开盘成交，强防 lookahead）。

说明:
- 本模块保留 `BacktestEngine` 这个历史类名以避免大面积断链；但不再维护旧的事件驱动回测实现。
- 若调用方缺少必要参数（symbol/start_date/end_date 等），会 fail-fast 报错，禁止返回"看起来像真的"模拟结果。
- 清债：仅接受契约对象（EvaluationRequest / EvaluationConfig）；不再支持 dict 入口，避免长期向后兼容技术债。
"""

from __future__ import annotations

import pandas as pd

from backtest.engine.real_daily_backtest import BacktestResultPayload, RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest


class BacktestEngine:
    """兼容入口：统一委托给 RealDailyBacktestEngine。"""

    def __init__(self) -> None:
        self._engine = RealDailyBacktestEngine()

    def run_backtest(
        self,
        request_or_config: EvaluationRequest | EvaluationConfig,
        *,
        strategy_instance: object | None = None,
        market_data: pd.DataFrame | dict[str, pd.DataFrame] | None = None,
    ) -> BacktestResultPayload:
        cfg = (
            request_or_config.config
            if isinstance(request_or_config, EvaluationRequest)
            else request_or_config
        )
        return self._engine.run_backtest(
            cfg,
            strategy_instance=strategy_instance,
            market_data=market_data,
        )


__all__ = ["BacktestEngine"]
