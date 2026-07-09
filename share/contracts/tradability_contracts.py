"""
文件路径：share/contracts/tradability_contracts.py
文件名：tradability_contracts.py
文件职责：
- 统一“可交易性检查”的输入/输出与原因码（供选股过滤、交易计划生成、回测撮合对齐口径）；
- 仅做 facts-only 判断，不下载数据、不生成假字段。
"""

from __future__ import annotations

from dataclasses import dataclass, field

JsonDict = dict[str, object]


@dataclass(frozen=True)
class TradabilityCheck:
    """某个 symbol 在某日的可交易性检查结果（最小集合，便于落盘与回放对齐）。"""

    symbol: str
    as_of_date: str
    is_tradable: bool
    reasons: list[str] = field(default_factory=list)
    facts_only: bool = True
    details: JsonDict = field(default_factory=dict)


__all__ = ["TradabilityCheck"]
