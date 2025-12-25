"""重构契约定义 - TOP3 复杂函数重构的接口契约
Contract-First 设计，确保重构前后接口兼容性
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any

import pandas as pd


class RefactorPhase(Enum):
    """重构阶段"""

    BEFORE = "before"
    AFTER = "after"


@dataclass
class FunctionContract:
    """函数契约定义"""

    function_name: str
    input_params: dict[str, Any]
    output_type: str
    output_schema: dict[str, Any]
    side_effects: list[str]
    exceptions: list[str]


# ==================== get_fund_data 契约 ====================
class IFundDataProvider(ABC):
    """资金数据提供者接口"""

    @abstractmethod
    def get_fund_data(
        self,
        start_date: str,
        end_date: str,
        data_types: list[str] | None = None,
        **kwargs,
    ) -> dict[str, pd.DataFrame]:
        """获取资金数据契约

        Args:
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            data_types: 数据类型列表 ['margin', 'block_trade', 'moneyflow', 'hsgt_flow']
            **kwargs: 扩展参数

        Returns:
            Dict[str, pd.DataFrame]: 各类资金数据字典

        Raises:
            RateLimitError: 频率限制错误
            DataFetchError: 数据获取错误

        """


# ==================== analyze_gaps 契约 ====================
class IGapAnalysisService(ABC):
    """缺口分析服务接口"""

    @abstractmethod
    def analyze_gaps(
        self,
        symbols: list[str] | None = None,
        data_type: Any = None,  # GapDataType
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> Any:  # GapAnalysisResult
        """缺口分析契约

        Args:
            symbols: 标的代码列表
            data_type: 数据类型枚举
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新缓存
            trace_id: 追踪ID
            start_date: 开始日期 YYYY-MM-DD
            end_date: 结束日期 YYYY-MM-DD

        Returns:
            GapAnalysisResult: 标准化缺口分析结果

        Raises:
            GapAnalysisException: 缺口分析异常

        """


# ==================== load_stock_daily 契约 ====================
class IStockDataLoader(ABC):
    """股票数据加载器接口"""

    @abstractmethod
    def load_stock_daily(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        adjust: str = "qfq",
        **kwargs,
    ) -> pd.DataFrame | None:
        """股票日线数据加载契约

        Args:
            symbol: 股票代码，6位数字格式
            start_date: 开始日期，YYYYMMDD格式
            end_date: 结束日期，YYYYMMDD格式
            adjust: 复权类型，默认'qfq'前复权
            **kwargs: 扩展参数

        Returns:
            Optional[pd.DataFrame]: 标准化股票数据或None

        Schema:
            - symbol: str, 股票代码
            - trade_date: str, 交易日期YYYYMMDD
            - open/high/low/close: float, OHLC价格
            - vol: int, 成交量
            - amount: float, 成交额

        Raises:
            RateLimitError: 频率限制错误
            ValidationError: 数据验证错误

        """


# ==================== I/O 对齐矩阵 ====================
IO_ALIGNMENT_MATRIX = {
    "get_fund_data": {
        "input_fields": {
            "start_date": {"type": "str", "format": "YYYYMMDD", "required": True},
            "end_date": {"type": "str", "format": "YYYYMMDD", "required": True},
            "data_types": {
                "type": "List[str]",
                "default": "['margin', 'block_trade', 'moneyflow', 'hsgt_flow']",
                "required": False,
            },
            "kwargs": {"type": "Dict[str, Any]", "required": False},
        },
        "output_fields": {
            "return_type": "Dict[str, pd.DataFrame]",
            "keys": ["margin", "block_trade", "moneyflow", "hsgt_flow"],
            "dataframe_columns": {
                "margin": [
                    "date",
                    "symbol",
                    "margin_balance",
                    "short_balance",
                    "margin_buy",
                    "short_sell",
                ],
                "block_trade": [
                    "date",
                    "symbol",
                    "block_price",
                    "block_volume",
                    "block_amount",
                ],
                "moneyflow": [
                    "date",
                    "symbol",
                    "small_buy",
                    "small_sell",
                    "medium_buy",
                    "medium_sell",
                    "large_buy",
                    "large_sell",
                    "xlarge_buy",
                    "xlarge_sell",
                ],
                "hsgt_flow": ["date", "symbol", "hsgt_buy", "hsgt_sell", "hsgt_net"],
            },
        },
    },
    "analyze_gaps": {
        "input_fields": {
            "symbols": {"type": "Optional[List[str]]", "required": False},
            "data_type": {
                "type": "GapDataType",
                "default": "GapDataType.STOCK",
                "required": False,
            },
            "use_full_market": {"type": "bool", "default": True, "required": False},
            "force_refresh": {"type": "bool", "default": False, "required": False},
            "trace_id": {"type": "Optional[str]", "required": False},
            "start_date": {"type": "Optional[str]", "format": "YYYY-MM-DD", "required": False},
            "end_date": {"type": "Optional[str]", "format": "YYYY-MM-DD", "required": False},
        },
        "output_fields": {
            "return_type": "GapAnalysisResult",
            "fields": {
                "data_type": "str",
                "total_symbols": "int",
                "total_gaps": "int",
                "gaps": "List[GapInfo]",
                "estimated_time_minutes": "float",
                "estimated_volume_mb": "int",
                "gate_decision": "GateDecision",
                "gate_message": "str",
                "diagnosis": "Dict[str, Any]",
                "trace_id": "str",
                "analysis_timestamp": "str",
                "cache_hit": "bool",
            },
        },
    },
    "load_stock_daily": {
        "input_fields": {
            "symbol": {"type": "str", "format": "6位数字", "required": True},
            "start_date": {"type": "str", "format": "YYYYMMDD", "required": True},
            "end_date": {"type": "str", "format": "YYYYMMDD", "required": True},
            "adjust": {"type": "str", "default": "qfq", "required": False},
            "kwargs": {"type": "Dict[str, Any]", "required": False},
        },
        "output_fields": {
            "return_type": "Optional[pd.DataFrame]",
            "columns": ["symbol", "trade_date", "open", "high", "low", "close", "vol", "amount"],
            "column_types": {
                "symbol": "str",
                "trade_date": "str",
                "open": "float",
                "high": "float",
                "low": "float",
                "close": "float",
                "vol": "int",
                "amount": "float",
            },
        },
    },
}


# ==================== 重构验收标准 ====================
REFACTOR_ACCEPTANCE_CRITERIA = {
    "complexity_reduction": {
        "target": "≥30%",
        "measurement": "圈复杂度降低",
    },
    "line_count_change": {
        "acceptable_range": "+20% to +50%",
        "reason": "拆分函数、增加注释、错误处理",
    },
    "test_coverage": {
        "line_coverage": "≥85%",
        "branch_coverage": "≥70%",
        "mutation_kill_rate": "≥60%",
    },
    "performance": {
        "no_regression": "执行时间不得超过原函数110%",
        "memory_usage": "内存使用不得超过原函数120%",
    },
    "compatibility": {
        "interface_compatibility": "100%向后兼容",
        "output_format": "完全一致",
        "exception_handling": "保持或增强",
    },
}
