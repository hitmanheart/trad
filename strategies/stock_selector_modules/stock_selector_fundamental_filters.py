"""
文件路径：strategies/stock_selector_modules/stock_selector_fundamental_filters.py
文件名：stock_selector_fundamental_filters.py
文件职责：从 strategies/stock_selector.py 拆分：基本面过滤规则（传统 lane 的硬门禁）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from zinfra.logging import get_logger

if TYPE_CHECKING:
    from strategies.stock_selector import StockSelector

logger = get_logger(__name__)
FUNDAMENTAL_FILTER_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


FundamentalAnalysis = dict[str, object]


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, str | int | float):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return default
    return default


def _fundamental_filter(
    self: StockSelector,
    symbol: str,
    min_score: float = 60.0,
    min_rating: str = "C",
    trace_id: str | None = None,
) -> FundamentalAnalysis | None:
    """综合财务筛选（统一使用本地 daily_basic 结果契约）

    Args:
        symbol: 股票代码
        min_score: 最低综合评分（0-100）
        min_rating: 最低评级（A+/A/B/C/D）
        trace_id: 追踪ID

    Returns:
        如果通过筛选，返回综合分析结果；否则返回None
    """
    try:
        as_of_yyyymmdd = self._get_as_of_yyyymmdd()

        daily_basic = self._load_daily_basic_snapshot(as_of_yyyymmdd)
        has_daily_basic = (daily_basic is not None) and (not daily_basic.empty)
        if (not has_daily_basic) or (str(symbol) not in daily_basic.index):
            return None

        row = daily_basic.loc[str(symbol)]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[-1]
        analysis = self._build_fundamental_analysis_from_daily_basic(
            symbol=str(symbol),
            row=row,
        )

        if "error" in analysis:
            logger.debug(
                "[%s] 财务分析失败: %s [trace_id=%s]",
                symbol,
                analysis["error"],
                trace_id,
            )
            return None

        # 获取综合评分和评级
        comprehensive_score = _float_value(analysis.get("comprehensive_score"), default=0.0)
        rating = str(analysis.get("rating", "D"))

        # 评级映射
        rating_map = {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}
        min_rating_value = rating_map.get(min_rating, 2)
        current_rating_value = rating_map.get(rating, 1)

        # 评分和评级筛选
        if comprehensive_score >= min_score and current_rating_value >= min_rating_value:
            logger.debug(
                "[%s] 通过财务筛选 - 评分:%.1f, 评级:%s [trace_id=%s]",
                symbol,
                comprehensive_score,
                rating,
                trace_id,
            )
            return analysis
        else:
            logger.debug(
                "[%s] 未通过财务筛选 - 评分:%.1f(要求≥%s), 评级:%s(要求≥%s) [trace_id=%s]",
                symbol,
                comprehensive_score,
                min_score,
                rating,
                min_rating,
                trace_id,
            )
            return None

    except FUNDAMENTAL_FILTER_EXCEPTIONS as e:
        logger.error("[%s] 财务筛选异常: %s [trace_id=%s]", symbol, e, trace_id)
        return None
