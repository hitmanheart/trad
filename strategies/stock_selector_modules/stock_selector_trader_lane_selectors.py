"""
文件路径：strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py
文件名：stock_selector_trader_lane_selectors.py
文件职责：从 strategies/stock_selector.py 拆分：按 trader_type 的 lane 选股实现（保持主文件为稳定入口）。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

import pandas as pd

from zinfra.logging import get_logger

if TYPE_CHECKING:
    from strategies.stock_selector import StockSelector

logger = get_logger(__name__)
LANE_SELECTOR_CONFIG_PARSE_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
)
LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS = (
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    OverflowError,
)
LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    FloatingPointError,
    OverflowError,
)
JsonDict = dict[str, object]
AnalysisPayload = Mapping[str, object]
LaneScoreRow = dict[str, object]
LaneDiagnostics = dict[str, object]


def _dict_value(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _float_value(value: object, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(cast(str | int | float, value))
    except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:
        return default


def _int_value(value: object, default: int = 0) -> int:
    if value is None:
        return default
    try:
        return int(cast(str | int | float, value))
    except LANE_SELECTOR_CONFIG_PARSE_EXCEPTIONS:
        return default


def _required_float_value(value: object) -> float:
    return float(cast(str | int | float, value))


def _score_value(row: Mapping[str, object]) -> float:
    return _float_value(row.get("score"), default=0.0)


def _symbol_value(row: Mapping[str, object]) -> str:
    return str(row.get("symbol") or "")


def _safe_get_daily_basic_local_feature(row: object, name: str) -> float | None:
    if row is None or not hasattr(row, "get"):
        return None
    try:
        value = pd.to_numeric(row.get(name), errors="coerce")
        if pd.isna(value):
            return None
        return float(value)
    except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:
        return None


def _build_stable_daily_basic_score_row(
    *,
    symbol: str,
    analysis: AnalysisPayload,
    feat_row: object,
) -> LaneScoreRow | None:
    avg_amount_60d = _safe_get_daily_basic_local_feature(feat_row, "avg_amount_60d")
    close_latest = _safe_get_daily_basic_local_feature(feat_row, "close_latest")
    vol_20d = _safe_get_daily_basic_local_feature(feat_row, "volatility_20d")
    float_mv_billion = _safe_get_daily_basic_local_feature(feat_row, "float_mv_billion")

    if avg_amount_60d is not None and avg_amount_60d < 5000.0:
        return None
    if close_latest is not None and close_latest < 1.0:
        return None

    bonus_score = 0.0
    advanced_val = _dict_value(analysis.get("advanced_valuation"))
    dividend_rating = advanced_val.get("dividend_rating", "unknown")
    if dividend_rating == "high":
        bonus_score += 5.0
    elif dividend_rating == "medium":
        bonus_score += 2.0

    if vol_20d is not None and vol_20d >= 0:
        bonus_score += max(0.0, (0.06 - vol_20d) / 0.06) * 5.0

    if float_mv_billion is not None and float_mv_billion > 0:
        bonus_score += min(float_mv_billion / 200.0, 1.0) * 2.0

    comp = _float_value(analysis.get("comprehensive_score"), default=0.0)
    final_score = comp + float(bonus_score)
    return {
        "symbol": symbol,
        "score": final_score,
        "comprehensive_score": comp,
        "rating": analysis.get("rating", "D"),
        "health_score": 0.0,
        "health_rating": "N/A",
        "profitability_rating": "N/A",
        "risk_level": "unknown",
        "dividend_rating": dividend_rating,
        "data_mode": "daily_basic",
    }


def _build_stable_comprehensive_score_row(
    *,
    symbol: str,
    analysis: AnalysisPayload,
) -> LaneScoreRow | None:
    scores = _dict_value(analysis.get("scores"))
    ratings = _dict_value(analysis.get("ratings"))
    risk_assessment = _dict_value(analysis.get("risk_assessment"))

    health_score = _float_value(scores.get("health"), default=0.0)
    health_rating = str(ratings.get("health", "D"))
    profitability_rating = str(ratings.get("profitability", "D"))
    risk_level = str(risk_assessment.get("risk_level", "high"))

    is_stable = (
        (health_score > 80 or health_rating in ["A+", "A"])
        and (profitability_rating in ["A+", "A"])
        and (risk_level == "low")
    )
    if not is_stable:
        return None

    bonus_score = 0.0
    if health_rating == "A+":
        bonus_score += 5
    if profitability_rating == "A+":
        bonus_score += 5

    advanced_val = _dict_value(analysis.get("advanced_valuation"))
    dividend_rating = advanced_val.get("dividend_rating", "low")
    if dividend_rating == "high":
        bonus_score += 5
    elif dividend_rating == "medium":
        bonus_score += 2

    comprehensive_score = _required_float_value(analysis["comprehensive_score"])
    final_score = comprehensive_score + bonus_score
    return {
        "symbol": symbol,
        "score": final_score,
        "comprehensive_score": comprehensive_score,
        "rating": analysis["rating"],
        "health_score": health_score,
        "health_rating": health_rating,
        "profitability_rating": profitability_rating,
        "risk_level": risk_level,
        "dividend_rating": dividend_rating,
        "data_mode": "comprehensive",
    }


def _safe_get_trend_local_return_bonus(local_feats: pd.DataFrame, symbol: str) -> float:
    try:
        if (
            isinstance(local_feats, pd.DataFrame)
            and (not local_feats.empty)
            and (symbol in local_feats.index)
        ):
            row = local_feats.loc[symbol]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[-1]
            value = row.get("return_20d")
            if value is None:
                return 0.0
            rr = pd.to_numeric(value, errors="coerce")
            if pd.notna(rr):
                return max(0.0, float(rr)) * 50.0
    except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:
        return 0.0
    return 0.0


def _build_trend_score_row(
    *,
    symbol: str,
    analysis: AnalysisPayload,
    growth_score: float,
    data_mode: str,
    rsi: float,
    ma_trend: str,
    local_feats: pd.DataFrame,
) -> LaneScoreRow:
    bonus_score = 0.0
    if data_mode != "daily_basic" and growth_score > 80:
        bonus_score += 5

    advanced_val = _dict_value(analysis.get("advanced_valuation"))
    peg = advanced_val.get("peg")
    peg_rating = advanced_val.get("peg_rating", "N/A")
    peg_value = _float_value(peg, default=float("nan"))
    if peg is not None and math.isfinite(peg_value) and peg_value < 2.0:
        bonus_score += 5

    if rsi > 60:
        bonus_score += 3

    bonus_score += _safe_get_trend_local_return_bonus(local_feats, symbol)
    comprehensive_score = _required_float_value(analysis["comprehensive_score"])
    final_score = comprehensive_score + bonus_score
    return {
        "symbol": symbol,
        "score": final_score,
        "comprehensive_score": comprehensive_score,
        "rating": analysis["rating"],
        "growth_score": growth_score,
        "peg": peg,
        "peg_rating": peg_rating,
        "rsi": rsi,
        "ma_trend": ma_trend,
        "data_mode": data_mode,
    }


def _build_opportunistic_score_row(
    *,
    symbol: str,
    analysis: AnalysisPayload,
    data_mode: str,
) -> LaneScoreRow:
    advanced_val = _dict_value(analysis.get("advanced_valuation"))
    peg = advanced_val.get("peg")
    peg_rating = advanced_val.get("peg_rating", "N/A")
    ev_rating = advanced_val.get("ev_ebitda_rating", "N/A")

    bonus_score = 0.0
    if peg_rating == "undervalued":
        bonus_score += 10
    if ev_rating == "undervalued":
        bonus_score += 10

    comprehensive_score = _required_float_value(analysis["comprehensive_score"])
    final_score = comprehensive_score + bonus_score
    return {
        "symbol": symbol,
        "score": final_score,
        "comprehensive_score": comprehensive_score,
        "rating": analysis["rating"],
        "peg": peg,
        "peg_rating": peg_rating,
        "data_mode": data_mode,
    }


def _build_lane_pending_diagnostics(
    *,
    selection_kind: str,
    as_of_yyyymmdd: str,
    stock_pool_size: int,
    scored_count: int,
    offline_mode: bool,
) -> LaneDiagnostics:
    return {
        "mode": "traditional",
        "selection_kind": str(selection_kind),
        "as_of_yyyymmdd": str(as_of_yyyymmdd),
        "candidate_count": int(stock_pool_size),
        "scored_count": int(scored_count),
        "fundamental_data_mode": "daily_basic" if offline_mode else "comprehensive",
    }


def _resolve_lane_data_mode(
    *, analysis: AnalysisPayload, offline_mode: bool
) -> str:
    return str(
        analysis.get("data_mode")
        or ("daily_basic" if offline_mode else "comprehensive")
    )


def _normalize_local_market_features(local_feats: pd.DataFrame) -> pd.DataFrame:
    if local_feats.empty or "symbol" not in local_feats.columns:
        return local_feats
    out = local_feats.copy()
    out["symbol"] = out["symbol"].astype(str)
    return out.set_index("symbol", drop=False)


def _finalize_traditional_lane_selection(
    self: StockSelector,
    *,
    stock_scores: list[LaneScoreRow],
    selection_kind: str,
    as_of_yyyymmdd: str,
    stock_pool_size: int,
    offline_mode: bool,
) -> list[str]:
    stock_scores.sort(key=_score_value, reverse=True)
    selected_stocks = [_symbol_value(item) for item in stock_scores[:20]]
    self._pending_scores = [_score_value(item) for item in stock_scores[: len(selected_stocks)]]
    self._pending_diagnostics = _build_lane_pending_diagnostics(
        selection_kind=selection_kind,
        as_of_yyyymmdd=str(as_of_yyyymmdd),
        stock_pool_size=stock_pool_size,
        scored_count=len(stock_scores),
        offline_mode=offline_mode,
    )
    self._pending_used_supervised = False
    return selected_stocks


def _build_stable_lane_score_row(
    *,
    symbol: str,
    analysis: AnalysisPayload,
    data_mode: str,
    local_feats: pd.DataFrame,
) -> LaneScoreRow | None:
    if data_mode == "daily_basic":
        feat_row = None
        if (
            isinstance(local_feats, pd.DataFrame)
            and (not local_feats.empty)
            and (symbol in local_feats.index)
        ):
            feat_row = local_feats.loc[symbol]
        return _build_stable_daily_basic_score_row(
            symbol=symbol,
            analysis=analysis,
            feat_row=feat_row,
        )

    return _build_stable_comprehensive_score_row(
        symbol=symbol,
        analysis=analysis,
    )


def _build_trend_lane_score_row(
    self: StockSelector,
    *,
    symbol: str,
    analysis: AnalysisPayload,
    data_mode: str,
    local_feats: pd.DataFrame,
    trace_id: str | None = None,
) -> LaneScoreRow | None:
    scores = _dict_value(analysis.get("scores"))
    growth_score = _float_value(scores.get("growth"), default=0.0)

    if data_mode != "daily_basic" and growth_score <= 70:
        logger.debug(
            "[%s] 成长性不足 - 成长评分:%.1f (要求>70) [trace_id=%s]",
            symbol,
            growth_score,
            trace_id,
        )
        return None

    try:
        indicators = self._get_basic_technical_indicators(symbol)
        rsi = _float_value(indicators.get("rsi"), default=50.0)
        macd_signal = _float_value(indicators.get("macd_signal"), default=0.0)
        ma_trend = str(indicators.get("ma_trend", "neutral"))
        tech_confirmed = 30 < rsi < 70 and macd_signal > 0 and ma_trend == "up"

        if not tech_confirmed:
            logger.debug(
                "[%s] 技术趋势不确认 - RSI:%.1f, MACD:%.2f, MA趋势:%s [trace_id=%s]",
                symbol,
                rsi,
                macd_signal,
                ma_trend,
                trace_id,
            )
            return None
    except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as tech_error:
        logger.debug("[%s] 技术指标计算失败: %s [trace_id=%s]", symbol, tech_error, trace_id)
        return None

    return _build_trend_score_row(
        symbol=symbol,
        analysis=analysis,
        growth_score=growth_score,
        data_mode=data_mode,
        rsi=rsi,
        ma_trend=ma_trend,
        local_feats=local_feats,
    )


def _build_explorer_soft_fundamental_entry(
    self: StockSelector,
    *,
    symbol: str,
    market_data: pd.DataFrame,
) -> tuple[str, float] | None:
    try:
        ti = self._get_basic_technical_indicators(str(symbol))
        ma_trend = str(ti.get("ma_trend") or "")
        rsi = _float_value(ti.get("rsi"), default=50.0)
        macd_sig = _float_value(ti.get("macd_signal"), default=0.0)
    except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:
        return None

    if ma_trend != "up" or macd_sig <= 0.0:
        return None
    if not (35.0 <= rsi < 78.0):
        return None

    try:
        row = market_data.loc[str(symbol)]
        volume = (
            float(row.get("volume", 0.0) or 0.0)
            if hasattr(row, "get")
            else 0.0
        )
    except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:
        return None
    if not math.isfinite(volume) or volume <= 0.0:
        return None

    soft_score = 0.0
    if ma_trend == "up":
        soft_score += 2.0
    if macd_sig > 0.0:
        soft_score += 1.5
    if 45.0 <= rsi <= 68.0:
        soft_score += 2.0
    else:
        soft_score += 0.5
    return str(symbol), float(soft_score)


def _select_explorer_stocks(
    self: StockSelector,
    *,
    market_env: Mapping[str, object],
    market_data: pd.DataFrame,
    trace_id: str,
) -> list[str]:
    """结构修复型探索选股（最小正式基线）。

    目标：
    - 先能稳定产出（不返回空），并落盘可回放事实；
    - 不使用随机/假数据兜底；
    - 风格上贴近 `structural_repair_v1`：更像“修复中”的票，
      而不是最高位追涨或深跌接飞刀。
    """
    if self.stock_pool is None:
        logger.warning("股票池未设置 [trace_id=%s]", trace_id)
        return []

    candidate_stocks = self._get_candidate_stocks(market_data, trace_id)
    if not candidate_stocks:
        self._pending_scores = []
        self._pending_diagnostics = {
            "mode": "explorer",
            "selection_kind": "empty_candidate_pool",
            "market_env": dict(market_env) if isinstance(market_env, dict) else {},
        }
        self._pending_used_supervised = False
        return []

    try:
        min_score = _float_value(self.config.get("explorer_min_score"), default=60.0)
    except LANE_SELECTOR_CONFIG_PARSE_EXCEPTIONS:  # noqa: BLE001
        min_score = 60.0
    try:
        candidate_limit = _int_value(self.config.get("explorer_candidate_limit"), default=200)
    except LANE_SELECTOR_CONFIG_PARSE_EXCEPTIONS:  # noqa: BLE001
        candidate_limit = 200
    candidate_limit = max(20, candidate_limit)

    base_scored: list[tuple[str, float]] = []
    drop_reasons: dict[str, int] = {}
    soft_entry_symbols: list[str] = []
    for sym in candidate_stocks:
        try:
            analysis = self._fundamental_filter(
                str(sym),
                min_score=float(min_score),
                min_rating="C",
                trace_id=trace_id,
            )
        except (
            RuntimeError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
        ):  # noqa: BLE001
            drop_reasons["fundamental_exception"] = drop_reasons.get(
                "fundamental_exception", 0
            ) + 1
            continue

        if analysis is None:
            drop_reasons["fundamental_filtered"] = drop_reasons.get(
                "fundamental_filtered", 0
            ) + 1
            soft_entry_symbols.append(str(sym))
            continue

        try:
            score = _float_value(analysis.get("comprehensive_score"), default=0.0)
        except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:  # noqa: BLE001
            drop_reasons["fundamental_non_finite"] = drop_reasons.get(
                "fundamental_non_finite", 0
            ) + 1
            continue

        if not math.isfinite(score):
            drop_reasons["fundamental_non_finite"] = drop_reasons.get(
                "fundamental_non_finite", 0
            ) + 1
            continue

        base_scored.append((str(sym), float(score)))

    if not base_scored and soft_entry_symbols:
        soft_scored = [
            candidate
            for candidate in (
                _build_explorer_soft_fundamental_entry(
                    self,
                    symbol=str(sym),
                    market_data=market_data,
                )
                for sym in soft_entry_symbols
            )
            if candidate is not None
        ]
        soft_scored.sort(key=lambda x: x[1], reverse=True)
        if soft_scored:
            base_scored = list(soft_scored)

    base_scored.sort(key=lambda x: x[1], reverse=True)
    pre_candidates = [s for s, _ in base_scored[:candidate_limit]]
    if not pre_candidates:
        self._pending_scores = []
        self._pending_diagnostics = {
            "mode": "explorer",
            "selection_kind": "no_structural_repair_candidate",
            "candidate_count": int(len(candidate_stocks)),
            "fundamental_scored_count": int(len(base_scored)),
            "pre_candidate_limit": int(candidate_limit),
            "pre_candidates_count": 0,
            "selected_count": 0,
            "drop_reasons": drop_reasons,
            "market_env": dict(market_env) if isinstance(market_env, dict) else {},
        }
        self._pending_used_supervised = False
        return []

    try:
        top_n = _int_value(self.config.get("explorer_top_n"), default=20)
    except LANE_SELECTOR_CONFIG_PARSE_EXCEPTIONS:  # noqa: BLE001
        top_n = 20
    top_n = max(20, top_n)

    base_map = {s: sc for s, sc in base_scored}
    final_scored: list[tuple[str, float]] = []
    for sym in pre_candidates:
        base_score = float(base_map.get(str(sym), 0.0) or 0.0)

        bonus = 0.0
        try:
            ti = self._get_basic_technical_indicators(str(sym))
            ma_trend = str(ti.get("ma_trend") or "")
            rsi = _float_value(ti.get("rsi"), default=50.0)
            macd_sig = _float_value(ti.get("macd_signal"), default=0.0)

            if ma_trend == "up":
                bonus += 2.0
            if macd_sig > 0:
                bonus += 1.5
            if 45.0 <= rsi <= 68.0:
                bonus += 2.0
            elif 35.0 <= rsi < 45.0:
                bonus += 0.5
            elif rsi >= 78.0:
                bonus -= 4.0
            elif rsi < 32.0 and macd_sig <= 0 and ma_trend != "up":
                bonus -= 3.0
        except LANE_SELECTOR_READONLY_NUMERIC_EXCEPTIONS:  # noqa: BLE001
            drop_reasons["technical_unavailable"] = drop_reasons.get(
                "technical_unavailable", 0
            ) + 1

        final = float(base_score) + float(bonus)
        if math.isfinite(final):
            final_scored.append((str(sym), final))
        else:
            drop_reasons["final_non_finite"] = drop_reasons.get(
                "final_non_finite", 0
            ) + 1

    final_scored.sort(key=lambda x: x[1], reverse=True)
    selected = [s for s, _ in final_scored[:top_n]]
    score_list = [float(sc) for _s, sc in final_scored[:top_n]]

    diagnostics = {
        "mode": "explorer",
        "selection_kind": "structural_repair_fundamental_then_light_technical",
        "candidate_count": int(len(candidate_stocks)),
        "fundamental_scored_count": int(len(base_scored)),
        "pre_candidate_limit": int(candidate_limit),
        "pre_candidates_count": int(len(pre_candidates)),
        "selected_count": int(len(selected)),
        "drop_reasons": drop_reasons,
        "market_env": dict(market_env) if isinstance(market_env, dict) else {},
    }

    self._pending_scores = score_list
    self._pending_diagnostics = diagnostics
    self._pending_used_supervised = False
    return selected


def _select_stable_stocks(
    self: StockSelector,
    market_env: Mapping[str, object],
    trace_id: str | None = None,
) -> list[str]:
    """选择稳健型股票（增强版：使用综合财务分析）"""
    if not self.stock_pool:
        logger.warning("股票池未设置 [trace_id=%s]", trace_id)
        return []

    try:
        selected_stocks = []
        stock_scores = []  # 用于排序

        as_of_yyyymmdd = self._get_as_of_yyyymmdd()
        offline_mode = bool(self._uses_daily_basic_fundamental_only())
        local_feats = _normalize_local_market_features(
            self._compute_local_market_features_from_snapshots(
                symbols=[str(s) for s in self.stock_pool],
                as_of_yyyymmdd=as_of_yyyymmdd,
            )
        )

        for symbol in self.stock_pool:
            try:
                sym = str(symbol)

                # 使用综合财务筛选（稳健型要求：综合评分≥70，评级≥B）
                # 离线(daily_basic-only)时：降低门槛，避免“字段缺失→全过滤”。
                min_score = 50.0 if offline_mode else 70.0
                min_rating = "C" if offline_mode else "B"
                analysis = self._fundamental_filter(
                    sym,
                    min_score=float(min_score),
                    min_rating=str(min_rating),
                    trace_id=trace_id,
                )

                if analysis is None:
                    continue

                data_mode = _resolve_lane_data_mode(
                    analysis=analysis,
                    offline_mode=offline_mode,
                )
                score_row = _build_stable_lane_score_row(
                    symbol=sym,
                    analysis=analysis,
                    data_mode=data_mode,
                    local_feats=local_feats,
                )
                if score_row is None:
                    if data_mode != "daily_basic":
                        scores = _dict_value(analysis.get("scores"))
                        ratings = _dict_value(analysis.get("ratings"))
                        risk_assessment = _dict_value(analysis.get("risk_assessment"))
                        health_score = _float_value(scores.get("health"), default=0.0)
                        health_rating = str(ratings.get("health", "D"))
                        profitability_rating = str(ratings.get("profitability", "D"))
                        risk_level = str(risk_assessment.get("risk_level", "high"))
                        logger.debug(
                            "[%s] 不符合稳健型标准 - 健康:%.1f/%s, 盈利:%s, 风险:%s [trace_id=%s]",
                            symbol,
                            health_score,
                            health_rating,
                            profitability_rating,
                            risk_level,
                            trace_id,
                        )
                    continue

                stock_scores.append(score_row)

            except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as e:
                logger.debug("处理股票 %s 时发生错误 [trace_id=%s]: %s", symbol, trace_id, e)
                continue

        selected_stocks = _finalize_traditional_lane_selection(
            self,
            stock_scores=stock_scores,
            selection_kind="stable",
            as_of_yyyymmdd=str(as_of_yyyymmdd),
            stock_pool_size=len(self.stock_pool),
            offline_mode=offline_mode,
        )

        logger.info(
            "稳健型股票选择完成，共选出 %s 只股票 （候选%s只） [trace_id=%s]",
            len(selected_stocks),
            len(stock_scores),
            trace_id,
        )

        if stock_scores:
            top_stock = stock_scores[0]
            logger.info(
                "Top稳健股: %s - 评分%.1f (综合%.1f + 稳健奖励), 评级%s, 健康%s, 盈利%s, 风险%s [trace_id=%s]",
                top_stock["symbol"],
                top_stock["score"],
                top_stock["comprehensive_score"],
                top_stock["rating"],
                top_stock["health_rating"],
                top_stock["profitability_rating"],
                top_stock["risk_level"],
                trace_id,
            )

        return selected_stocks

    except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as e:
        logger.error("选择稳健型股票时发生错误 [trace_id=%s]: %s", trace_id, e)
        return []


def _select_trend_stocks(
    self: StockSelector,
    market_env: Mapping[str, object],
    trace_id: str | None = None,
) -> list[str]:
    """选择趋势型股票（增强版：使用综合财务分析+技术指标）"""
    if not self.stock_pool:
        logger.warning("股票池未设置 [trace_id=%s]", trace_id)
        return []

    try:
        selected_stocks = []
        stock_scores = []  # 用于排序

        as_of_yyyymmdd = self._get_as_of_yyyymmdd()
        offline_mode = bool(self._uses_daily_basic_fundamental_only())
        local_feats = _normalize_local_market_features(
            self._compute_local_market_features_from_snapshots(
                symbols=[str(s) for s in self.stock_pool],
                as_of_yyyymmdd=as_of_yyyymmdd,
            )
        )

        for symbol in self.stock_pool:
            try:
                # 使用综合财务筛选（趋势型要求：综合评分≥65，成长评分>70）
                sym = str(symbol)
                min_score = 40.0 if offline_mode else 65.0
                analysis = self._fundamental_filter(
                    sym, min_score=float(min_score), min_rating="C", trace_id=trace_id
                )

                if analysis is None:
                    continue

                data_mode = _resolve_lane_data_mode(
                    analysis=analysis,
                    offline_mode=offline_mode,
                )
                score_row = _build_trend_lane_score_row(
                    self,
                    symbol=sym,
                    analysis=analysis,
                    data_mode=data_mode,
                    local_feats=local_feats,
                    trace_id=trace_id,
                )
                if score_row is None:
                    continue

                stock_scores.append(score_row)

            except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as e:
                logger.error("计算股票 %s 时出错 [trace_id=%s]: %s", symbol, trace_id, e)
                continue

        selected_stocks = _finalize_traditional_lane_selection(
            self,
            stock_scores=stock_scores,
            selection_kind="trend",
            as_of_yyyymmdd=str(as_of_yyyymmdd),
            stock_pool_size=len(self.stock_pool),
            offline_mode=offline_mode,
        )

        logger.info(
            "趋势型选股完成，选中 %s 只股票 （候选%s只） [trace_id=%s]",
            len(selected_stocks),
            len(stock_scores),
            trace_id,
        )

        if stock_scores:
            top_stock = stock_scores[0]
            logger.info(
                "Top趋势股: %s - 评分%.1f (综合%.1f + 趋势奖励), 评级%s, 成长%.1f, PEG:%s, RSI:%.1f [trace_id=%s]",
                top_stock["symbol"],
                top_stock["score"],
                top_stock["comprehensive_score"],
                top_stock["rating"],
                top_stock["growth_score"],
                top_stock["peg_rating"],
                top_stock["rsi"],
                trace_id,
            )

        return selected_stocks

    except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as e:
        logger.error("选择趋势型股票时发生错误 [trace_id=%s]: %s", trace_id, e)
        return []


def _select_opportunistic_stocks(
    self: StockSelector,
    market_env: Mapping[str, object],
    trace_id: str | None = None,
) -> list[str]:
    """选择机会型股票（增强版：使用综合财务分析）"""
    if not self.stock_pool:
        logger.warning("股票池未设置 [trace_id=%s]", trace_id)
        return []

    try:
        selected_stocks = []
        stock_scores = []  # 用于排序

        as_of_yyyymmdd = self._get_as_of_yyyymmdd()
        offline_mode = bool(self._uses_daily_basic_fundamental_only())

        for symbol in self.stock_pool:
            try:
                # 使用综合财务筛选（机会型要求：综合评分≥60）
                sym = str(symbol)
                min_score = 45.0 if offline_mode else 60.0
                analysis = self._fundamental_filter(
                    sym, min_score=float(min_score), min_rating="C", trace_id=trace_id
                )

                if analysis is None:
                    continue

                data_mode = _resolve_lane_data_mode(
                    analysis=analysis,
                    offline_mode=offline_mode,
                )

                stock_scores.append(
                    _build_opportunistic_score_row(
                        symbol=sym,
                        analysis=analysis,
                        data_mode=data_mode,
                    )
                )

            except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as e:
                logger.error("分析股票 %s 基本面时出错 [trace_id=%s]: %s", symbol, trace_id, e)
                continue

        selected_stocks = _finalize_traditional_lane_selection(
            self,
            stock_scores=stock_scores,
            selection_kind="opportunistic",
            as_of_yyyymmdd=str(as_of_yyyymmdd),
            stock_pool_size=len(self.stock_pool),
            offline_mode=offline_mode,
        )

        logger.info(
            "机会型选股完成，选中 %s 只股票 （候选%s只） [trace_id=%s]",
            len(selected_stocks),
            len(stock_scores),
            trace_id,
        )

        if stock_scores:
            top_stock = stock_scores[0]
            logger.info(
                "Top机会股: %s - 评分%.1f (综合%.1f + 低估奖励), 评级%s, PEG:%s [trace_id=%s]",
                top_stock["symbol"],
                top_stock["score"],
                top_stock["comprehensive_score"],
                top_stock["rating"],
                top_stock["peg_rating"],
                trace_id,
            )

        return selected_stocks

    except LANE_SELECTOR_BEST_EFFORT_EXCEPTIONS as e:
        logger.error("选择机会型股票时发生错误 [trace_id=%s]: %s", trace_id, e)
        return []
