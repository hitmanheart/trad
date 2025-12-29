"""
文件路径：zservices/data/gap_analysis/types.py
文件名：types.py
主要职责：缺口分析领域模型与返回结构（GateDecision/GapInfo/GapAnalysisResult）。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

class GateDecision(Enum):
    """门控决策"""
    PASS = "pass"  # 通过，可以继续下载
    WARN = "warn"  # 警告，降级处理
    BLOCK = "block"  # 阻塞，禁止下载
@dataclass
class GapInfo:
    """缺口信息"""
    symbol: str
    data_type: str
    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD
    gap_days: int  # 缺口天数
    priority: str = "normal"  # normal, high, critical
    metadata: dict[str, Any] = field(default_factory=dict)  # 元数据
@dataclass
class GapAnalysisResult:
    """缺口分析结果"""
    data_type: str
    total_symbols: int
    total_gaps: int
    gaps: list[GapInfo]
    estimated_time_minutes: float
    estimated_volume_mb: int
    gate_decision: GateDecision
    gate_message: str
    diagnosis: dict[str, Any]
    trace_id: str
    analysis_timestamp: str
    cache_hit: bool = False

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        result = asdict(self)
        # gaps格式转换
        result["gaps"] = [
            {
                "symbol": gap.symbol,
                "date_range": {"start": gap.start_date, "end": gap.end_date},
                "gap_days": gap.gap_days,
                "priority": gap.priority,
                "metadata": gap.metadata,
            }
            for gap in self.gaps
        ]
        result["gate_decision"] = self.gate_decision.value
        return result


__all__ = [
    "GateDecision",
    "GapInfo",
    "GapAnalysisResult",
]
