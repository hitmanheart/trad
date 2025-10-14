#!/usr/bin/env python3
"""
数据适配器模块 - 整合现有analysis.py和datasets.py能力
将旧的市场环境组件能力适配到新架构中"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from share.types.market_environment_types import (
    ConceptHeatInfo,
    MarketEnvironment,
    MarketEnvironmentScore,
    TrendDirection,
    VolatilityState,
)

logger = logging.getLogger(__name__)


@dataclass
class ConceptAnalysisConfig:
    """概念分析配置"""

    # 热度计算参数
    price_weight: float = 0.6
    volume_weight: float = 0.4

    # 趋势判断参数
    short_ma_period: int = 5
    long_ma_period: int = 20
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9

    # 热度等级阈值
    high_heat_threshold: float = 5.0
    medium_heat_threshold: float = 2.0


@dataclass
class MarketAnalysisConfig:
    """市场分析配置"""

    # 趋势分析参数
    short_ma_period: int = 10
    long_ma_period: int = 30
    trend_strength_threshold: float = 0.02

    # 波动性分析参数
    volatility_window: int = 20
    high_vol_threshold: float = 0.3
    low_vol_threshold: float = 0.1

    # 成交量分析参数
    volume_ma_period: int = 20
    volume_surge_threshold: float = 2.0


class ConceptHeatAnalyzer:
    """概念板块热度分析器 - 整合analysis.py的概念分析能力"""

    def __init__(self, config: ConceptAnalysisConfig | None = None):
        self.config = config or ConceptAnalysisConfig()

    def analyze_concept_heat(
        self,
        concept_data: pd.DataFrame,
        timestamp: datetime | None = None,
    ) -> list[ConceptHeatInfo]:
        """
        分析概念板块热度
        整合原analysis.py中的analyze_concept_heat函数能力
        """

        if concept_data.empty:
            logger.warning("概念数据为空")
            return []

        results = []

        # 确保必要的列存在
        required_columns = ["concept_name", "pct_chg", "volume"]
        missing_columns = [col for col in required_columns if col not in concept_data.columns]
        if missing_columns:
            logger.error(f"缺少必要列: {missing_columns}")
            return []

        # 计算成交量排名
        concept_data = concept_data.copy()
        concept_data["volume_rank"] = concept_data["volume"].rank(ascending=False, pct=True)

        for _, row in concept_data.iterrows():
            try:
                # 计算热度得分
                heat_score = self._calculate_heat_score(row)

                # 确定热度等级
                heat_level = self._determine_heat_level(heat_score)

                # 计算热度排名
                heat_rank = self._calculate_heat_rank(row, concept_data)

                concept_info = ConceptHeatInfo(
                    concept_name=str(row["concept_name"]),
                    heat_score=float(heat_score),
                    heat_level=heat_level,
                    price_change_pct=float(row["pct_chg"]),
                    volume_rank=float(heat_rank),
                    trend_signal="neutral",  # 默认中性信号
                    macd_signal=None,
                )

                results.append(concept_info)

            except Exception as e:
                logger.error(f"分析概念 {row.get('concept_name', 'unknown')} 失败: {e}")
                continue

        # 按热度得分排序
        results.sort(key=lambda x: x.heat_score, reverse=True)

        return results

    def predict_concept_trend(
        self,
        concept_data: pd.DataFrame,
        concept_name: str,
    ) -> dict[str, Any]:
        """
        预测概念板块趋势
        整合原analysis.py中的predict_concept_trend函数能力
        """

        try:
            # 筛选指定概念的数据
            concept_df = concept_data[concept_data["concept_name"] == concept_name].copy()

            if concept_df.empty:
                logger.warning(f"未找到概念 {concept_name} 的数据")
                return self._get_default_trend_result()

            # 确保数据按时间排序
            if "date" in concept_df.columns:
                # 使用set_index和sort_index来避免sort_values的类型检查问题
                concept_df = concept_df.set_index("date").sort_index().reset_index()

            # 计算移动平均线
            close_series = pd.Series(concept_df["close"])
            short_ma = pd.Series(close_series.rolling(window=self.config.short_ma_period).mean())
            long_ma = pd.Series(close_series.rolling(window=self.config.long_ma_period).mean())

            # 计算MACD
            macd_result = self._calculate_macd(pd.Series(close_series))

            # 判断趋势方向
            trend_direction = self._determine_trend_direction(
                pd.Series(short_ma), pd.Series(long_ma), macd_result
            )

            # 计算趋势强度
            trend_strength = self._calculate_trend_strength(pd.Series(short_ma), pd.Series(long_ma))

            # 生成信号
            signal = self._generate_trend_signal(trend_direction, trend_strength, macd_result)

            return {
                "concept_name": concept_name,
                "trend_direction": trend_direction,
                "trend_strength": float(trend_strength),
                "signal": signal,
                "ma_short": float(short_ma.iloc[-1])
                if len(short_ma) > 0 and not np.isnan(short_ma.iloc[-1])
                else None,
                "ma_long": float(long_ma.iloc[-1])
                if len(long_ma) > 0 and not np.isnan(long_ma.iloc[-1])
                else None,
                "macd": float(macd_result.get("macd", 0.0)),
                "dif": float(macd_result.get("dif", 0.0)),
                "dea": float(macd_result.get("dea", 0.0)),
            }

        except Exception as e:
            logger.error(f"概念趋势预测失败: {e}")
            return self._get_default_trend_result()

    def predict_all_concept_trends(
        self,
        concept_data: pd.DataFrame,
        lookback_period: int = 20,
    ) -> pd.DataFrame:
        """
        预测所有概念板块趋势
        完全整合原analysis.py中的predict_concept_trend函数
        """

        try:
            if concept_data.empty:
                logger.warning("概念数据为空")
                return pd.DataFrame()

            # 确保必要的列存在
            required_columns = ["concept_name", "close", "date"]
            missing_columns = [col for col in required_columns if col not in concept_data.columns]
            if missing_columns:
                logger.error(f"缺少必要列: {missing_columns}")
                return concept_data

            # 按概念和日期排序
            concept_data = concept_data.sort_values(["concept_name", "date"])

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

            logger.info(f"预测了 {concept_data['concept_name'].nunique()} 个概念的趋势")
            return concept_data

        except Exception as e:
            logger.error(f"概念趋势预测失败: {e}")
            return concept_data

    def _calculate_heat_score(self, concept_row: pd.Series) -> float:
        """计算热度得分"""

        # 价格变化得分
        price_score = float(concept_row["pct_chg"]) * self.config.price_weight

        # 成交量得分（基于排名）
        volume_score = (1 - float(concept_row["volume_rank"])) * 10 * self.config.volume_weight

        # 综合得分
        heat_score = price_score + volume_score

        return max(0.0, heat_score)

    def _determine_heat_level(self, heat_score: float) -> str:
        """确定热度等级"""
        if heat_score >= self.config.high_heat_threshold:
            return "high"
        elif heat_score >= self.config.medium_heat_threshold:
            return "medium"
        else:
            return "low"

    def _calculate_heat_rank(self, concept_row: pd.Series, all_concepts: pd.DataFrame) -> float:
        """计算热度排名"""
        # 基于涨跌幅和成交量的综合排名
        all_concepts = all_concepts.copy()
        all_concepts["heat_score"] = (
            all_concepts["pct_chg"] * self.config.price_weight
            + (1 - all_concepts["volume_rank"]) * 10 * self.config.volume_weight
        )

        concept_heat = self._calculate_heat_score(concept_row)
        rank = (all_concepts["heat_score"] > concept_heat).sum() / len(all_concepts)

        return 1.0 - rank  # 转换为排名（1为最高）

    def _calculate_macd(self, prices: pd.Series) -> dict[str, float]:
        """计算MACD指标"""

        try:
            # 计算EMA
            ema_fast = prices.ewm(span=self.config.macd_fast).mean()
            ema_slow = prices.ewm(span=self.config.macd_slow).mean()

            # 计算MACD值
            macd_line = ema_fast - ema_slow

            # 计算信号线
            signal_line = macd_line.ewm(span=self.config.macd_signal).mean()

            # 计算柱状图
            histogram = macd_line - signal_line

            return {
                "macd": float(macd_line.iloc[-1])
                if len(macd_line) > 0 and not np.isnan(macd_line.iloc[-1])
                else 0.0,
                "signal": float(signal_line.iloc[-1])
                if len(signal_line) > 0 and not np.isnan(signal_line.iloc[-1])
                else 0.0,
                "histogram": float(histogram.iloc[-1])
                if len(histogram) > 0 and not np.isnan(histogram.iloc[-1])
                else 0.0,
            }

        except Exception as e:
            logger.error(f"计算MACD失败: {e}")
            return {"macd": 0.0, "signal": 0.0, "histogram": 0.0}

    def _determine_trend_direction(
        self,
        short_ma: pd.Series,
        long_ma: pd.Series,
        macd_result: dict[str, float],
    ) -> str:
        """判断趋势方向"""

        if len(short_ma) == 0 or len(long_ma) == 0:
            return "neutral"

        # 基于移动平均线
        ma_signal = "neutral"
        if (
            not np.isnan(short_ma.iloc[-1])
            and not np.isnan(long_ma.iloc[-1])
            and short_ma.iloc[-1] > long_ma.iloc[-1]
        ):
            ma_signal = "up"
        elif (
            not np.isnan(short_ma.iloc[-1])
            and not np.isnan(long_ma.iloc[-1])
            and short_ma.iloc[-1] < long_ma.iloc[-1]
        ):
            ma_signal = "down"

        # 基于MACD
        macd_signal = "neutral"
        if macd_result["macd"] > macd_result["signal"] and macd_result["histogram"] > 0:
            macd_signal = "up"
        elif macd_result["macd"] < macd_result["signal"] and macd_result["histogram"] < 0:
            macd_signal = "down"

        # 综合判断
        if ma_signal == "up" and macd_signal == "up":
            return "up"
        elif ma_signal == "down" and macd_signal == "down":
            return "down"
        else:
            return "neutral"

    def _calculate_trend_strength(self, short_ma: pd.Series, long_ma: pd.Series) -> float:
        """计算趋势强度"""

        if len(short_ma) == 0 or len(long_ma) == 0:
            return 0.0

        # 基于移动平均线的分离度
        if not np.isnan(long_ma.iloc[-1]) and long_ma.iloc[-1] != 0:
            divergence = abs(short_ma.iloc[-1] - long_ma.iloc[-1]) / long_ma.iloc[-1]
            return min(divergence * 10, 1.0)  # 归一化到[0, 1]

        return 0.0

    def _generate_trend_signal(
        self,
        trend_direction: str,
        trend_strength: float,
        macd_result: dict[str, float],
    ) -> str:
        """生成趋势信号"""

        # 强趋势阈值
        strong_threshold = 0.5

        if trend_direction == "up" and trend_strength > strong_threshold:
            return "strong_bullish"
        elif trend_direction == "up":
            return "bullish"
        elif trend_direction == "down" and trend_strength > strong_threshold:
            return "strong_bearish"
        elif trend_direction == "down":
            return "bearish"
        else:
            return "neutral"

    def _get_default_trend_result(self) -> dict[str, Any]:
        """获取默认趋势结果"""
        return {
            "concept_name": "",
            "trend_direction": "neutral",
            "trend_strength": 0.0,
            "signal": "neutral",
            "short_ma": None,
            "long_ma": None,
            "macd": {"macd": 0.0, "signal": 0.0, "histogram": 0.0},
            "timestamp": datetime.now(),
        }


class MarketEnvironmentAnalyzer:
    """市场环境分析器 - 整合analysis.py的市场环境分析能力"""

    def __init__(self, config: MarketAnalysisConfig | None = None):
        self.config = config or MarketAnalysisConfig()

    def analyze_market_environment(
        self,
        index_data: pd.DataFrame,
        concept_heat_features: dict[str, float] | None = None,
    ) -> MarketEnvironmentScore:
        """
        分析市场环境类型概率分布
        整合原analysis.py中的analyze_market_environment函数能力
        """

        try:
            if index_data.empty:
                logger.warning("指数数据为空")
                return self._get_default_environment_score()

            # 分析趋势
            trend_analysis = self._analyze_trend(index_data)

            # 分析波动性
            volatility_analysis = self._analyze_volatility(index_data)

            # 分析成交量
            volume_analysis = self._analyze_volume(index_data)

            # 计算环境概率
            environment_probs = self._calculate_environment_probabilities(
                trend_analysis,
                volatility_analysis,
                volume_analysis,
                concept_heat_features,
            )

            # 确定主要环境
            main_environment = max(environment_probs.keys(), key=lambda x: environment_probs[x])
            confidence = environment_probs[main_environment]

            # 确定波动率状态
            volatility_state = self._determine_volatility_state(volatility_analysis)

            # 确定趋势方向
            trend_direction = self._determine_trend_direction(trend_analysis)

            return MarketEnvironmentScore(
                environment=main_environment,
                confidence=float(confidence),
                probability_distribution=environment_probs,
                volatility_state=volatility_state,
                trend_direction=trend_direction,
                trend_strength=float(trend_analysis.get("strength", 0.0)),
                timestamp=datetime.now(),
            )

        except Exception as e:
            logger.error(f"市场环境分析失败: {e}")
            return self._get_default_environment_score()

    def _analyze_trend(self, index_data: pd.DataFrame) -> dict[str, float]:
        """分析趋势"""

        try:
            # 计算移动平均线
            close_series = pd.Series(index_data["close"])
            short_ma = pd.Series(close_series.rolling(window=self.config.short_ma_period).mean())
            long_ma = pd.Series(close_series.rolling(window=self.config.long_ma_period).mean())

            # 趋势方向
            trend_direction = 0.0
            if (
                len(short_ma) > 0
                and len(long_ma) > 0
                and not np.isnan(short_ma.iloc[-1])
                and not np.isnan(long_ma.iloc[-1])
            ):
                if short_ma.iloc[-1] > long_ma.iloc[-1]:
                    trend_direction = 1.0
                elif short_ma.iloc[-1] < long_ma.iloc[-1]:
                    trend_direction = -1.0

            # 趋势强度
            trend_strength = 0.0
            if (
                len(short_ma) > 0
                and len(long_ma) > 0
                and not np.isnan(long_ma.iloc[-1])
                and long_ma.iloc[-1] != 0
            ):
                trend_strength = abs(short_ma.iloc[-1] - long_ma.iloc[-1]) / long_ma.iloc[-1]

            return {
                "direction": float(trend_direction),
                "strength": float(min(trend_strength, 1.0)),
            }

        except Exception as e:
            logger.error(f"趋势分析失败: {e}")
            return {"direction": 0.0, "strength": 0.0}

    def _analyze_volatility(self, index_data: pd.DataFrame) -> dict[str, Any]:
        """分析波动性"""

        try:
            # 计算收益率
            returns = pd.Series(index_data["close"].pct_change().dropna())

            if returns.empty:
                return {"level": 0.0, "state": "medium"}

            # 计算历史波动率
            volatility = returns.rolling(window=self.config.volatility_window).std().iloc[-1]

            # 年化波动率
            annualized_vol = volatility * np.sqrt(252)

            # 波动性状态
            vol_state = "medium"
            if annualized_vol > self.config.high_vol_threshold:
                vol_state = "high"
            elif annualized_vol < self.config.low_vol_threshold:
                vol_state = "low"

            return {
                "level": float(min(annualized_vol, 1.0)),
                "state": vol_state,
            }

        except Exception as e:
            logger.error(f"波动性分析失败: {e}")
            return {"level": 0.0, "state": "medium"}

    def _analyze_volume(self, index_data: pd.DataFrame) -> dict[str, Any]:
        """分析成交量"""

        try:
            if "volume" not in index_data.columns:
                return {"surge": 0.0, "trend": "normal"}

            # 计算成交量移动平均
            volume_ma = pd.Series(
                index_data["volume"].rolling(window=self.config.volume_ma_period).mean()
            )

            if volume_ma.empty:
                return {"surge": 0.0, "trend": "normal"}

            # 成交量激增程度
            current_volume = index_data["volume"].iloc[-1]
            avg_volume = volume_ma.iloc[-1]

            volume_surge = current_volume / avg_volume if avg_volume > 0 else 1.0

            # 成交量趋势
            volume_trend = "normal"
            if volume_surge > self.config.volume_surge_threshold:
                volume_trend = "surge"
            elif volume_surge < 0.5:
                volume_trend = "low"

            return {
                "surge": float(min(volume_surge, 5.0)),  # 限制最大值
                "trend": volume_trend,
            }

        except Exception as e:
            logger.error(f"成交量分析失败: {e}")
            return {"surge": 0.0, "trend": "normal"}

    def _calculate_environment_probabilities(
        self,
        trend_analysis: dict[str, float],
        volatility_analysis: dict[str, Any],
        volume_analysis: dict[str, Any],
        concept_heat_features: dict[str, float] | None = None,
    ) -> dict[MarketEnvironment, float]:
        """计算环境概率分布"""

        # 初始化概率
        probs = {env: 0.1 for env in MarketEnvironment}  # 基础概率

        # 基于趋势的概率调整
        trend_direction = trend_analysis["direction"]
        trend_strength = trend_analysis["strength"]

        if trend_direction > 0 and trend_strength > 0.3:
            probs[MarketEnvironment.TREND_UP] += 0.4
        elif trend_direction < 0 and trend_strength > 0.3:
            probs[MarketEnvironment.TREND_DOWN] += 0.4

        # 基于波动性的概率调整
        vol_state = volatility_analysis["state"]

        if vol_state == "high":
            probs[MarketEnvironment.HIGH_VOLATILITY] += 0.3
        elif vol_state == "low" and abs(trend_direction) < 0.3:
            probs[MarketEnvironment.RANGE_BOUND] += 0.3

        # 基于成交量的概率调整
        volume_surge = volume_analysis["surge"]
        if volume_surge > 2.0:
            # 成交量激增，增加趋势环境概率
            if trend_direction > 0:
                probs[MarketEnvironment.TREND_UP] += 0.2
            elif trend_direction < 0:
                probs[MarketEnvironment.TREND_DOWN] += 0.2
            else:
                probs[MarketEnvironment.HIGH_VOLATILITY] += 0.2

        # 基于概念热度的概率调整
        if concept_heat_features:
            avg_heat = concept_heat_features.get("avg_heat_score", 0.0)
            if avg_heat > 3.0:
                probs[MarketEnvironment.TREND_UP] += 0.1
            elif avg_heat < -3.0:
                probs[MarketEnvironment.TREND_DOWN] += 0.1

        # 归一化概率
        total_prob = sum(probs.values())
        if total_prob > 0:
            probs = {env: prob / total_prob for env, prob in probs.items()}

        return probs

    def _get_default_environment_distribution(self) -> dict[MarketEnvironment, float]:
        """获取默认环境分布"""
        return {env: 0.2 for env in MarketEnvironment}

    def _get_default_environment_score(self) -> MarketEnvironmentScore:
        """获取默认环境评分"""
        from share.types.market_environment_types import TrendDirection, VolatilityState

        default_distribution = self._get_default_environment_distribution()
        return MarketEnvironmentScore(
            environment=MarketEnvironment.NEUTRAL,
            confidence=0.2,
            probability_distribution=default_distribution,
            volatility_state=VolatilityState.MEDIUM,
            trend_direction=TrendDirection.SIDEWAYS,
            trend_strength=0.0,
            timestamp=datetime.now(),
        )

    def _determine_volatility_state(self, volatility_analysis: dict[str, Any]) -> "VolatilityState":
        """确定波动率状态"""
        from share.types.market_environment_types import VolatilityState

        vol_state = volatility_analysis.get("state", "medium")
        if vol_state == "high":
            return VolatilityState.HIGH
        elif vol_state == "low":
            return VolatilityState.LOW
        else:
            return VolatilityState.MEDIUM

    def _determine_trend_direction(self, trend_analysis: dict[str, float]) -> "TrendDirection":
        """确定趋势方向"""
        from share.types.market_environment_types import TrendDirection

        trend_direction = trend_analysis.get("direction", 0.0)
        if trend_direction > 0.1:
            return TrendDirection.UPWARD
        elif trend_direction < -0.1:
            return TrendDirection.DOWNWARD
        else:
            return TrendDirection.SIDEWAYS
