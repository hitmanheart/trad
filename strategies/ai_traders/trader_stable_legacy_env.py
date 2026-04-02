"""
文件路径：strategies/ai_traders/trader_stable_legacy_env.py
文件名：trader_stable_legacy_env.py
文件职责：为正式 runtime 提供显式 legacy 单标的 Env 导入面。

说明：
- 当前 `TradingEnv` 实现仍暂存于 `trader_stable.py`；
- 这里先收口一个带 `legacy_env` 语义的模块名，避免正式 runtime 继续从 `trader_stable.py`
  直接引用历史单标的 Env，降低“看起来像正式 stable trader 核心职责”的误读；
- 这一步属于最小入侵过渡层，不新增第二套实现，不改变任何训练/回测/信号语义。
"""

from __future__ import annotations

from .trader_stable import TradingEnv

__all__ = ["TradingEnv"]
