#!/usr/bin/env python3
"""
市场环境分析组件模块
"""

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class MarketAnalyzer:
    """市场分析器类"""

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化市场分析器

        Args:
            config: 配置参数
        """
        self.config = config or {}
        self.lookback_period = self.config.get("lookback_period", 20)
        self.volatility_window = self.config.get("volatility_window", 10)

        logger.info("市场分析器初始化完成")

    def analyze_market_environment(self, data: pd.DataFrame) -> dict[str, Any]:
        """
        分析市场环境

        Args:
            data: 市场数据

        Returns:
            市场环境分析结果
        """
        try:
            if data.empty:
                return {"status": "no_data", "environment": "unknown"}

            # 趋势分析
            trend_analysis = self._analyze_trend(data)

            # 波动性分析
            volatility_analysis = self._analyze_volatility(data)

            # 成交量分析
            volume_analysis = self._analyze_volume(data)

            # 综合环境判断
            environment = self._determine_environment(
                trend_analysis, volatility_analysis, volume_analysis
            )

            return {
                "status": "success",
                "environment": environment,
                "trend_analysis": trend_analysis,
                "volatility_analysis": volatility_analysis,
                "volume_analysis": volume_analysis,
                "timestamp": pd.Timestamp.now(),
            }

        except Exception as e:
            logger.error(f"分析市场环境时发生错误: {e}")
            return {"status": "error", "environment": "unknown", "error": str(e)}

    def _analyze_trend(self, data: pd.DataFrame) -> dict[str, Any]:
        """分析趋势"""
        try:
            if len(data) < self.lookback_period:
                return {"direction": "unknown", "strength": 0.0}

            # 计算移动平均线
            ma_short = data["close"].rolling(window=5).mean()
            ma_long = data["close"].rolling(window=self.lookback_period).mean()

            current_short = ma_short.iloc[-1]
            current_long = ma_long.iloc[-1]

            # 趋势方向
            if current_short > current_long:
                direction = "upward"
                strength = (current_short - current_long) / current_long
            elif current_short < current_long:
                direction = "downward"
                strength = (current_long - current_short) / current_long
            else:
                direction = "sideways"
                strength = 0.0

            # 价格动量
            price_change = (
                data["close"].iloc[-1] - data["close"].iloc[-self.lookback_period]
            ) / data["close"].iloc[-self.lookback_period]

            return {
                "direction": direction,
                "strength": abs(strength),
                "price_momentum": price_change,
                "ma_short": current_short,
                "ma_long": current_long,
            }

        except Exception as e:
            logger.error(f"分析趋势时发生错误: {e}")
            return {"direction": "unknown", "strength": 0.0}

    def _analyze_volatility(self, data: pd.DataFrame) -> dict[str, Any]:
        """分析波动性"""
        try:
            if len(data) < self.volatility_window:
                return {"level": "unknown", "value": 0.0}

            # 计算收益率
            returns = data["close"].pct_change().dropna()

            # 波动率
            volatility = returns.rolling(window=self.volatility_window).std().iloc[-1]

            # 年化波动率
            annualized_volatility = volatility * np.sqrt(252)

            # 波动性等级
            if annualized_volatility < 0.15:
                level = "low"
            elif annualized_volatility < 0.25:
                level = "medium"
            else:
                level = "high"

            # VIX类似指标（基于价格范围）
            if "high" in data.columns and "low" in data.columns:
                price_range = (data["high"] - data["low"]) / data["close"]
                avg_range = price_range.rolling(window=self.volatility_window).mean().iloc[-1]
            else:
                avg_range = 0.0

            return {
                "level": level,
                "value": volatility,
                "annualized": annualized_volatility,
                "price_range": avg_range,
            }

        except Exception as e:
            logger.error(f"分析波动性时发生错误: {e}")
            return {"level": "unknown", "value": 0.0}

    def _analyze_volume(self, data: pd.DataFrame) -> dict[str, Any]:
        """分析成交量"""
        try:
            if "volume" not in data.columns or len(data) < 10:
                return {"trend": "unknown", "relative_level": 0.0}

            # 成交量移动平均
            volume_ma = data["volume"].rolling(window=10).mean()
            current_volume = data["volume"].iloc[-1]
            avg_volume = volume_ma.iloc[-1]

            # 相对成交量水平
            relative_level = current_volume / avg_volume if avg_volume > 0 else 1.0

            # 成交量趋势
            recent_volumes = data["volume"].tail(5)
            volume_trend_slope = np.polyfit(range(len(recent_volumes)), recent_volumes, 1)[0]

            if volume_trend_slope > 0:
                trend = "increasing"
            elif volume_trend_slope < 0:
                trend = "decreasing"
            else:
                trend = "stable"

            return {
                "trend": trend,
                "relative_level": relative_level,
                "current_volume": current_volume,
                "average_volume": avg_volume,
                "trend_slope": volume_trend_slope,
            }

        except Exception as e:
            logger.error(f"分析成交量时发生错误: {e}")
            return {"trend": "unknown", "relative_level": 0.0}

    def _determine_environment(
        self,
        trend_analysis: dict[str, Any],
        volatility_analysis: dict[str, Any],
        volume_analysis: dict[str, Any],
    ) -> str:
        """确定市场环境"""
        try:
            trend_direction = trend_analysis.get("direction", "unknown")
            trend_strength = trend_analysis.get("strength", 0.0)
            volatility_level = volatility_analysis.get("level", "unknown")
            volume_trend = volume_analysis.get("trend", "unknown")

            # 牛市环境
            if (
                trend_direction == "upward"
                and trend_strength > 0.02
                and volatility_level in ["low", "medium"]
                and volume_trend == "increasing"
            ):
                return "bull_market"

            # 熊市环境
            if (
                trend_direction == "downward"
                and trend_strength > 0.02
                and volatility_level in ["medium", "high"]
            ):
                return "bear_market"

            # 震荡市场
            if trend_direction == "sideways" or trend_strength < 0.01:
                if volatility_level == "high":
                    return "volatile_sideways"
                else:
                    return "calm_sideways"

            # 高波动环境
            if volatility_level == "high":
                return "high_volatility"

            # 默认为中性
            return "neutral"

        except Exception as e:
            logger.error(f"确定市场环境时发生错误: {e}")
            return "unknown"

    def analyze_concept_performance(
        self, concept_data: pd.DataFrame, lookback_period: int = 20
    ) -> dict[str, Any]:
        """
        分析概念板块表现

        Args:
            concept_data: 概念数据
            lookback_period: 回看期间

        Returns:
            概念分析结果
        """
        try:
            if concept_data.empty:
                return {"status": "no_data", "concepts": []}

            # 按概念名称和交易日期排序
            concept_data = concept_data.sort_values(by=["concept_name", "trade_date"])

            # 计算移动平均线
            concept_data["ma_short"] = (
                concept_data.groupby("concept_name")["close"]
                .rolling(window=5, min_periods=1)
                .mean()
                .reset_index(level=0, drop=True)
            )
            concept_data["ma_long"] = (
                concept_data.groupby("concept_name")["close"]
                .rolling(window=lookback_period, min_periods=1)
                .mean()
                .reset_index(level=0, drop=True)
            )

            # 计算收益率
            concept_data["return"] = (
                concept_data.groupby("concept_name")["close"]
                .pct_change()
                .reset_index(level=0, drop=True)
            )

            # 获取最新数据
            latest_data = concept_data.groupby("concept_name").last()

            # 计算概念表现指标
            concepts = []
            for concept_name, row in latest_data.iterrows():
                concept_info = {
                    "name": concept_name,
                    "current_price": row["close"],
                    "ma_short": row["ma_short"],
                    "ma_long": row["ma_long"],
                    "trend_signal": "bullish" if row["ma_short"] > row["ma_long"] else "bearish",
                    "latest_return": row["return"],
                }
                concepts.append(concept_info)

            # 按表现排序
            concepts.sort(key=lambda x: x["latest_return"], reverse=True)

            return {
                "status": "success",
                "concepts": concepts,
                "total_concepts": len(concepts),
                "bullish_count": sum(1 for c in concepts if c["trend_signal"] == "bullish"),
                "bearish_count": sum(1 for c in concepts if c["trend_signal"] == "bearish"),
            }

        except Exception as e:
            logger.error(f"分析概念表现时发生错误: {e}")
            return {"status": "error", "concepts": [], "error": str(e)}

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.lookback_period = self.config.get("lookback_period", self.lookback_period)
        self.volatility_window = self.config.get("volatility_window", self.volatility_window)

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取分析器状态"""
        return {
            "analyzer_name": "MarketAnalyzer",
            "config": self.config,
            "lookback_period": self.lookback_period,
            "volatility_window": self.volatility_window,
        }


def create_market_analyzer(config: dict[str, Any] | None = None) -> MarketAnalyzer:
    """
    创建市场分析器实例

    Args:
        config: 配置参数

    Returns:
        MarketAnalyzer实例
    """
    return MarketAnalyzer(config)


# 向后兼容性函数别名
def analyze_concept_heat(concept_data: pd.DataFrame) -> pd.DataFrame:
    """
    分析概念板块热度（向后兼容函数）

    Args:
        concept_data: 概念板块数据

    Returns:
        带有热度分析的概念数据
    """
    try:
        required_columns = ["trade_date", "pct_chg"]
        volume_col = "volume" if "volume" in concept_data.columns else "vol"

        if volume_col not in ["volume", "vol"]:
            logger.error("Concept data must contain 'vol' or 'volume' column")
            return concept_data

        for col in required_columns:
            if col not in concept_data.columns:
                logger.error(f"Concept data must contain '{col}' column")
                return concept_data

        # 计算概念板块热度得分 (结合涨跌幅和成交量)
        concept_data["vol_rank"] = concept_data.groupby("trade_date")[volume_col].rank(pct=True)
        concept_data["heat_score"] = concept_data["pct_chg"] * concept_data["vol_rank"]

        # 按日期对热度得分排序
        concept_data["heat_rank"] = concept_data.groupby("trade_date")["heat_score"].rank(
            ascending=False
        )

        # 定义热度等级
        def assign_heat_level(series):
            bins = [0, series.quantile(0.2), series.quantile(0.5), series.quantile(1.0)]
            labels = ["high", "medium", "low"]
            return pd.cut(series, bins=bins, labels=labels, include_lowest=True)

        concept_data["heat_level"] = concept_data.groupby("trade_date")["heat_rank"].transform(
            assign_heat_level
        )

        latest_date = concept_data["trade_date"].max()
        n_concepts = concept_data["concept_name"].nunique()
        logger.info(f"Analyzed heat for {n_concepts} concepts on {latest_date}")
        return concept_data

    except Exception as e:
        logger.error(f"Failed to analyze concept heat: {e}")
        return concept_data


def predict_concept_trend(concept_data: pd.DataFrame, lookback_period: int = 20) -> pd.DataFrame:
    """
    预测概念板块趋势（向后兼容函数）

    Args:
        concept_data: 概念板块历史数据
        lookback_period: 回溯周期

    Returns:
        包含趋势预测的概念板块数据
    """
    try:
        if "close" not in concept_data.columns or "concept_name" not in concept_data.columns:
            logger.error("Concept data must contain 'close' and 'concept_name' columns")
            return concept_data

        # 按概念名和日期排序
        concept_data = concept_data.sort_values(by=["concept_name", "trade_date"])

        # 计算移动平均线
        concept_data["ma_short"] = (
            concept_data.groupby("concept_name")["close"]
            .rolling(window=5, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )
        concept_data["ma_long"] = (
            concept_data.groupby("concept_name")["close"]
            .rolling(window=lookback_period, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )

        # 计算MACD
        ema12 = concept_data.groupby("concept_name")["close"].ewm(span=12, adjust=False).mean()
        ema26 = concept_data.groupby("concept_name")["close"].ewm(span=26, adjust=False).mean()
        concept_data["dif"] = (ema12 - ema26).reset_index(level=0, drop=True)
        concept_data["dea"] = (
            concept_data.groupby("concept_name")["dif"]
            .ewm(span=9, adjust=False)
            .mean()
            .reset_index(level=0, drop=True)
        )
        concept_data["macd"] = (concept_data["dif"] - concept_data["dea"]) * 2

        # 综合判断趋势
        concept_data["trend"] = "neutral"
        concept_data.loc[
            (concept_data["ma_short"] > concept_data["ma_long"]) & (concept_data["macd"] > 0),
            "trend",
        ] = "up"
        concept_data.loc[
            (concept_data["ma_short"] < concept_data["ma_long"]) & (concept_data["macd"] < 0),
            "trend",
        ] = "down"

        logger.info(f"Predicted trends for {concept_data['concept_name'].nunique()} concepts")
        return concept_data
    except Exception as e:
        logger.error(f"Failed to predict concept trend: {e}")
        return concept_data


def analyze_market_environment(index_data: pd.DataFrame, concept_data: pd.DataFrame = None) -> dict:
    """
    分析市场环境类型概率分布（向后兼容函数）

    Args:
        index_data: 指数数据
        concept_data: 概念板块数据 (可选)

    Returns:
        各市场环境类型的概率分布
    """
    fallback_types = ["trend_up", "trend_down", "volatile", "range_bound", "unknown"]
    default_prob = {env: 1 / len(fallback_types) for env in fallback_types}

    try:
        if index_data.empty:
            return default_prob

        # 计算趋势强度 (例如：使用短期和长期均线的关系)
        ma5 = index_data["close"].rolling(window=5).mean().iloc[-1]
        ma20 = index_data["close"].rolling(window=20).mean().iloc[-1]
        trend_strength = (ma5 - ma20) / ma20 * 100  # 百分比形式

        # 计算波动性 (例如：使用最近N天的标准差)
        volatility = index_data["pct_chg"].rolling(window=20).std().iloc[-1]

        # 计算概念板块热度特征
        avg_heat = 0
        if concept_data is not None and not concept_data.empty:
            if "heat_score" in concept_data.columns:
                avg_heat = concept_data.groupby("trade_date")["heat_score"].mean().iloc[-1]

        # 基于规则估算概率
        env_probabilities = {
            "trend_up": max(0, min(1, (trend_strength + 1) / 4)),
            "trend_down": max(0, min(1, (-trend_strength + 1) / 4)),
            "volatile": max(0, min(1, (volatility - 0.1) / 0.2)),
            "range_bound": max(0, min(1, (0.3 - volatility) / 0.2 - avg_heat * 0.1)),
            "unknown": 0.1,  # 保留一个小的未知概率
        }

        # 归一化概率
        total_prob = sum(env_probabilities.values())
        if total_prob > 0:
            env_probabilities = {k: v / total_prob for k, v in env_probabilities.items()}
        else:
            return default_prob

        logger.info(f"Market environment probabilities: {env_probabilities}")
        return env_probabilities

    except Exception as e:
        logger.error(f"Failed to analyze market environment: {e}")
        return default_prob
