"""
文件路径：strategies/opponent_signal_generator.py
文件名：opponent_signal_generator.py
主要功能/职责：迁移 shim（兼容旧导入路径），委托到 canonical 信号生成服务。
"""

from __future__ import annotations

from typing import Any


class OpponentSignalGenerator:
    """兼容旧接口：为 DataUpdateScheduler 的 SIGNAL_GENERATION 提供稳定导入面。"""

    def generate_signals(self, selected_symbols: list[str], *, analysis_date: str) -> Any:
        from zservices.trading.signal_generation_service import generate_signals_dataframe

        return generate_signals_dataframe(
            selected_symbols=selected_symbols,
            analysis_date=analysis_date,
        )


__all__ = ["OpponentSignalGenerator"]
