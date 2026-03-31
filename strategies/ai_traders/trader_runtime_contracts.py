"""
文件路径：strategies/ai_traders/trader_runtime_contracts.py
文件名：trader_runtime_contracts.py
文件职责：定义 4 个 trader 的正式轻量运行时契约，只约束生产信号与学习字段读取接口。
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

import pandas as pd


@runtime_checkable
class TraderSignalRuntimeContract(Protocol):
    """4 个 trader 的正式生产信号契约。"""

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        """基于本地 OHLCV 生成确定性交易信号。"""


@runtime_checkable
class TraderLearningFieldsRuntimeContract(Protocol):
    """4 个 trader 的正式学习字段读取契约。"""

    def generate_learning_fields(
        self,
        ohlcv: pd.DataFrame,
        prediction: dict[str, Any] | None = None,
        portfolio_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """从正式训练产物中读取 shadow 学习字段。"""
