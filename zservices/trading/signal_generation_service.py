"""
文件路径：zservices/trading/signal_generation_service.py
文件名：signal_generation_service.py
主要功能/职责：提供“交易信号生成”的稳定 canonical 入口（供每日工作流与后续演进使用）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SignalGenerationConfig:
    """信号生成配置（最小稳定口径）。"""

    max_position_size: float = 0.1
    target_gross_exposure: float = 1.0


def _dedup_keep_order(symbols: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in symbols:
        ss = str(s)
        if ss and ss not in seen:
            seen.add(ss)
            out.append(ss)
    return out


def generate_signals_dataframe(
    *,
    selected_symbols: list[str],
    analysis_date: str,
    config: SignalGenerationConfig | None = None,
) -> Any:
    """生成 signals DataFrame（供调度器落盘为 CSV）。

    说明（设计约束）：
    - 该服务是 canonical 入口；`strategies/opponent_signal_generator.py` 仅允许做 thin shim。
    - 当前阶段实现为“可验证闭环”的确定性基线：对候选标的做等权 long-only 分配；
      后续演进可在不破坏字段契约的前提下引入更强 evidence / governed artifacts。
    """
    if not analysis_date:
        raise ValueError("analysis_date is required")
    if not isinstance(selected_symbols, list):
        raise ValueError("selected_symbols must be a list")

    symbols = _dedup_keep_order([str(s) for s in selected_symbols if str(s)])
    if not symbols:
        raise ValueError("selected_symbols is empty")

    cfg = config or SignalGenerationConfig()
    try:
        import pandas as pd
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("pandas is required for signal generation") from exc

    # 目标：总暴露约为 target_gross_exposure；单标的受 max_position_size 约束。
    n = len(symbols)
    base = float(cfg.target_gross_exposure) / float(max(1, n))
    per_symbol = min(float(cfg.max_position_size), base)

    rows: list[dict[str, object]] = []
    for sym in symbols:
        rows.append(
            {
                "symbol": sym,
                "position_size": float(per_symbol),
                "signal_strength": 1.0,
                "analysis_date": str(analysis_date),
            },
        )
    return pd.DataFrame(rows)


__all__ = [
    "SignalGenerationConfig",
    "generate_signals_dataframe",
]
