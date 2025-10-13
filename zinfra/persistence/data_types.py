"""数据工具类"""

from dataclasses import dataclass
from enum import Enum
from typing import Any


class HealthStatus(Enum):
    """健康状态枚举"""

    HEALTHY = "healthy"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class IndicatorResult:
    """指标结果类"""

    status: HealthStatus
    timestamp: str
    details: dict[str, Any]
    recommendations: list[str]
    quality_score: float = 1.0
