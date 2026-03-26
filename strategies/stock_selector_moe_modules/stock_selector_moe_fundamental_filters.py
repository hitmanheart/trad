"""
文件路径：strategies/stock_selector_moe_modules/stock_selector_moe_fundamental_filters.py
文件名：stock_selector_moe_fundamental_filters.py
文件职责：从 strategies/stock_selector_moe.py 拆分：基本面过滤规则（传统 lane 的硬门禁）。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

def _fundamental_filter(
    self,
    symbol: str,
    min_score: float = 60.0,
    min_rating: str = "C",
    trace_id: str | None = None,
) -> dict[str, Any] | None:
    """综合财务筛选（使用FundamentalAnalyzer的comprehensive_analysis）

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

        # 离线优先：当前本地 SSOT 仅覆盖 daily_basic（日频快照）。若强依赖
        # “成长/盈利/健康”等财报字段，会导致筛选链路产空。
        daily_basic = self._load_daily_basic_snapshot(as_of_yyyymmdd)
        has_daily_basic = (daily_basic is not None) and (not daily_basic.empty)

        # 在线/全量基本面：仅在明确注入 loader 时启用；否则使用 daily_basic-only。
        use_comprehensive = bool(
            getattr(self.fundamental_analyzer, "tushare_loader", None)
        )
        if use_comprehensive:
            analysis = self.fundamental_analyzer.comprehensive_analysis(symbol)
            if isinstance(analysis, dict) and "data_mode" not in analysis:
                analysis["data_mode"] = "comprehensive"
        else:
            if (not has_daily_basic) or (str(symbol) not in daily_basic.index):
                return None

            row = daily_basic.loc[str(symbol)]
            pe = pd.to_numeric(row.get("pe"), errors="coerce")
            pb = pd.to_numeric(row.get("pb"), errors="coerce")
            ps = pd.to_numeric(row.get("ps"), errors="coerce")
            dv_ttm = pd.to_numeric(row.get("dv_ttm"), errors="coerce")

            dividend_yield = None
            try:
                if pd.notna(dv_ttm):
                    v = float(dv_ttm)
                    if v >= 0:
                        dividend_yield = v / 100.0
            except Exception:
                dividend_yield = None

            score = 0.0
            try:
                if pd.notna(pe):
                    v = float(pe)
                    if v > 0:
                        score += max(0.0, 30.0 - v) * 2.0  # 0..60
            except Exception:
                pass
            try:
                if pd.notna(pb):
                    v = float(pb)
                    if v > 0:
                        score += max(0.0, 5.0 - v) * 10.0  # 0..50
            except Exception:
                pass
            try:
                if dividend_yield is not None:
                    score += min(float(dividend_yield), 0.05) / 0.05 * 10.0
            except Exception:
                pass
            score = float(max(0.0, min(100.0, score)))

            if score >= 90:
                rating = "A+"
                recommendation = "强烈推荐"
            elif score >= 80:
                rating = "A"
                recommendation = "推荐"
            elif score >= 70:
                rating = "B"
                recommendation = "谨慎推荐"
            elif score >= 60:
                rating = "C"
                recommendation = "观望"
            else:
                rating = "D"
                recommendation = "不推荐"

            def _dividend_rating(y: float | None) -> str:
                if y is None:
                    return "unknown"
                if y >= 0.03:
                    return "high"
                if y >= 0.01:
                    return "medium"
                return "low"

            analysis = {
                "symbol": str(symbol),
                "data_mode": "daily_basic",
                "comprehensive_score": score,
                "rating": rating,
                "recommendation": recommendation,
                "scores": {
                    "valuation": score,
                    "growth": 0.0,
                    "profitability": 0.0,
                    "health": 0.0,
                },
                "ratings": {"profitability": "N/A", "health": "N/A"},
                "advanced_valuation": {
                    "peg": None,
                    "peg_rating": "N/A",
                    "ev_ebitda": None,
                    "ev_ebitda_rating": "N/A",
                    "dividend_yield": dividend_yield,
                    "dividend_rating": _dividend_rating(dividend_yield),
                },
                "risk_assessment": {
                    "risk_level": "unknown",
                    "risk_count": 0,
                    "risks": [],
                    "summary": "本地仅有 daily_basic 快照，缺少财报健康/偿债口径",
                },
                "raw_daily_basic": {
                    "pe": None if pd.isna(pe) else float(pe),
                    "pb": None if pd.isna(pb) else float(pb),
                    "ps": None if pd.isna(ps) else float(ps),
                    "dv_ttm": None if pd.isna(dv_ttm) else float(dv_ttm),
                },
            }

        if "error" in analysis:
            logger.debug(f"[{symbol}] 财务分析失败: {analysis['error']} [trace_id={trace_id}]")
            return None

        # 获取综合评分和评级
        comprehensive_score = analysis.get("comprehensive_score", 0)
        rating = analysis.get("rating", "D")

        # 评级映射
        rating_map = {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}
        min_rating_value = rating_map.get(min_rating, 2)
        current_rating_value = rating_map.get(rating, 1)

        # 评分和评级筛选
        if comprehensive_score >= min_score and current_rating_value >= min_rating_value:
            logger.debug(
                f"[{symbol}] 通过财务筛选 - 评分:{comprehensive_score:.1f}, 评级:{rating} "
                f"[trace_id={trace_id}]"
            )
            return analysis
        else:
            logger.debug(
                f"[{symbol}] 未通过财务筛选 - "
                f"评分:{comprehensive_score:.1f}(要求≥{min_score}), "
                f"评级:{rating}(要求≥{min_rating}) [trace_id={trace_id}]"
            )
            return None

    except Exception as e:
        logger.error(f"[{symbol}] 财务筛选异常: {e} [trace_id={trace_id}]")
        return None
