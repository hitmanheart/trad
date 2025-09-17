"""核心数据类型定义

定义系统中使用的基础数据类型和结构。
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict

import pandas as pd


@dataclass
class StockData:
    """股票数据结构"""

    symbol: str
    data: pd.DataFrame
    timestamp: datetime


@dataclass
class IndicatorConfig:
    """技术指标配置"""

    name: str
    params: Dict[str, Any]
    enabled: bool = True


@dataclass
class IndicatorResult:
    """技术指标计算结果"""

    indicator_name: str
    values: pd.Series
    metadata: Dict[str, Any]


class HealthStatus(Enum):
    """健康状态枚举"""

    HEALTHY = "healthy"
    WARNING = "warning"
    ERROR = "error"
    UNKNOWN = "unknown"
