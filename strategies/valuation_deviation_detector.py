from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import TypeAlias, cast

import numpy as np
import pandas as pd

from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer
from zinfra.logging import get_logger

logger = get_logger(__name__)
READONLY_VALUATION_DEVIATION_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    FloatingPointError,
    OverflowError,
)

_DeviationSignal: TypeAlias = dict[str, str | float]


@dataclass
class ValuationDeviationConfig:
    """估值偏差检测配置"""

    # 时间窗口配置
    short_term_days: int = 20  # 短期时间窗口
    medium_term_days: int = 60  # 中期时间窗口
    long_term_days: int = 252  # 长期时间窗口，约一年

    # 分位数配置
    undervalued_percentile: float = 0.2  # 低估分位数，20分位数
    overvalued_percentile: float = 0.8  # 高估分位数，80分位数

    # 权重配置
    pe_weight: float = 0.3
    pb_weight: float = 0.25
    ps_weight: float = 0.15
    pcf_weight: float = 0.15
    fund_flow_weight: float = 0.15

    # 资金行为配置
    significant_inflow_threshold: float = 0.05  # 5%的显著资金流入
    significant_outflow_threshold: float = -0.05  # 5%的显著资金流出

    # 偏差修正配置
    min_deviation_score: float = 3.0  # 最小偏差分数
    max_deviation_score: float = 10.0  # 最大偏差分数


class ValuationDeviationDetector:
    """短期估值偏差检测器

    核心功能：
    1. 计算PE/PB等估值指标的历史分位数
    2. 识别短期估值偏差信号
    3. 结合资金行为判断是否修正预期
    4. 综合估值偏差评估

    边界说明：
    - 当前主计算只依赖调用方显式传入的 `valuation_data / fund_flow_data`；
    - 不会在内部隐式初始化 `FundamentalAnalyzer`，也不把它当行为必需；
    - `fundamental_analyzer` 属性仅为兼容历史对象结构保留，不代表当前正式主链仍依赖它。
    """

    def __init__(
        self,
        config: ValuationDeviationConfig | None = None,
        fundamental_analyzer: object | None = None,
        fund_behavior_analyzer: FundBehaviorAnalyzer | None = None,
    ):
        self.config = config or ValuationDeviationConfig()
        # 当前估值偏差计算只依赖 valuation_data / fund_flow_data；
        # 保留属性仅为兼容旧调用方，避免再隐式初始化已退役的基本面大模块。
        self.fundamental_analyzer = fundamental_analyzer
        self.fund_behavior_analyzer = fund_behavior_analyzer or FundBehaviorAnalyzer()

        logger.info("估值偏差检测器初始化完成")

    def calculate_valuation_percentiles(
        self,
        symbol: str,
        valuation_data: pd.DataFrame,
        current_date: str | None = None,
    ) -> dict:
        """计算估值指标的历史分位数
        Args:
            symbol: 股票代码
            valuation_data: 估值数据，包含pe_ratio, pb_ratio, ps_ratio, pcf_ratio等
            current_date: 当前日期，默认为最新日期
        Returns:
            包含历史分位数的字典
        """
        try:
            if current_date is None:
                current_date = valuation_data.index[-1]

            # 获取当前估值指标
            current_pe = (
                valuation_data.loc[current_date, "pe_ratio"]
                if "pe_ratio" in valuation_data.columns
                else None
            )
            current_pb = (
                valuation_data.loc[current_date, "pb_ratio"]
                if "pb_ratio" in valuation_data.columns
                else None
            )
            current_ps = (
                valuation_data.loc[current_date, "ps_ratio"]
                if "ps_ratio" in valuation_data.columns
                else None
            )
            current_pcf = (
                valuation_data.loc[current_date, "pcf_ratio"]
                if "pcf_ratio" in valuation_data.columns
                else None
            )

            # 计算不同时间窗口的分位数
            percentiles = {}

            for period_name, days in [
                ("short_term", self.config.short_term_days),
                ("medium_term", self.config.medium_term_days),
                ("long_term", self.config.long_term_days),
            ]:
                end_date = pd.to_datetime(current_date)
                start_date = end_date - timedelta(days=days)

                period_data = valuation_data[valuation_data.index >= start_date]

                if len(period_data) < 10:  # 数据量太少，跳过
                    continue

                period_percentiles = {}

                # PE分位数
                if current_pe is not None and "pe_ratio" in period_data.columns:
                    pe_values = period_data["pe_ratio"].dropna()
                    if len(pe_values) > 0:
                        period_percentiles["pe_percentile"] = (pe_values <= current_pe).mean() * 100
                        period_percentiles["pe_median"] = pe_values.median()
                        period_percentiles["pe_std"] = pe_values.std()

                # PB分位数
                if current_pb is not None and "pb_ratio" in period_data.columns:
                    pb_values = period_data["pb_ratio"].dropna()
                    if len(pb_values) > 0:
                        period_percentiles["pb_percentile"] = (pb_values <= current_pb).mean() * 100
                        period_percentiles["pb_median"] = pb_values.median()
                        period_percentiles["pb_std"] = pb_values.std()

                # PS分位数
                if current_ps is not None and "ps_ratio" in period_data.columns:
                    ps_values = period_data["ps_ratio"].dropna()
                    if len(ps_values) > 0:
                        period_percentiles["ps_percentile"] = (ps_values <= current_ps).mean() * 100
                        period_percentiles["ps_median"] = ps_values.median()
                        period_percentiles["ps_std"] = ps_values.std()

                # PCF分位数
                if current_pcf is not None and "pcf_ratio" in period_data.columns:
                    pcf_values = period_data["pcf_ratio"].dropna()
                    if len(pcf_values) > 0:
                        period_percentiles["pcf_percentile"] = (
                            pcf_values <= current_pcf
                        ).mean() * 100
                        period_percentiles["pcf_median"] = pcf_values.median()
                        period_percentiles["pcf_std"] = pcf_values.std()

                percentiles[period_name] = period_percentiles

            result = {
                "symbol": symbol,
                "current_date": current_date,
                "current_valuation": {
                    "pe_ratio": current_pe,
                    "pb_ratio": current_pb,
                    "ps_ratio": current_ps,
                    "pcf_ratio": current_pcf,
                },
                "percentiles": percentiles,
            }

            logger.info("股票 %s 估值分位数计算完成", symbol)
            return result

        except READONLY_VALUATION_DEVIATION_EXCEPTIONS as e:
            logger.error("计算估值分位数失败: %s", e)
            return {"error": str(e)}

    def detect_valuation_deviation(
        self,
        symbol: str,
        valuation_data: pd.DataFrame,
        fund_flow_data: pd.DataFrame | None = None,
        current_date: str | None = None,
    ) -> dict:
        """检测估值偏差信号
        Args:
            symbol: 股票代码
            valuation_data: 估值数据
            fund_flow_data: 资金流数据
            current_date: 当前日期

        Returns:
            估值偏差分析结果

        约束：
            - 必须由调用方显式传入估值数据；
            - 当前不会通过 `fundamental_analyzer` 回补或构造估值输入；
            - 因此该检测器是否可运行，取决于 `valuation_data / fund_flow_data` 是否齐备，而不是旧基本面分析器是否存在。

        """
        try:
            # 1. 计算估值分位数
            percentile_result = self.calculate_valuation_percentiles(
                symbol,
                valuation_data,
                current_date,
            )

            if "error" in percentile_result:
                return percentile_result

            # 2. 识别估值偏差信号
            deviation_signals = self._identify_deviation_signals(percentile_result)

            # 3. 分析资金行为
            fund_behavior = self._analyze_fund_behavior(symbol, fund_flow_data, current_date)

            # 4. 计算综合偏差评分
            deviation_score = self._calculate_deviation_score(deviation_signals, fund_behavior)

            # 5. 生成投资建议
            investment_suggestion = self._generate_investment_suggestion(
                deviation_score,
                deviation_signals,
            )

            result = {
                "symbol": symbol,
                "current_date": current_date or valuation_data.index[-1],
                "percentile_analysis": percentile_result,
                "deviation_signals": deviation_signals,
                "fund_behavior": fund_behavior,
                "deviation_score": deviation_score,
                "investment_suggestion": investment_suggestion,
                "confidence_level": self._calculate_confidence_level(
                    deviation_signals,
                    fund_behavior,
                ),
            }

            logger.info("股票 %s 估值偏差检测完成，偏差评分: %.2f", symbol, deviation_score)
            return result

        except READONLY_VALUATION_DEVIATION_EXCEPTIONS as e:
            logger.error("估值偏差检测失败: %s", e)
            return {"error": str(e)}

    def _identify_deviation_signals(self, percentile_result: dict) -> dict:
        """识别估值偏差信号"""
        undervalued_signals: list[_DeviationSignal] = []
        overvalued_signals: list[_DeviationSignal] = []
        neutral_signals: list[_DeviationSignal] = []

        # 取短期分位数，主要关注
        short_term = percentile_result["percentiles"].get("short_term", {})

        for metric in ["pe_percentile", "pb_percentile", "ps_percentile", "pcf_percentile"]:
            if metric in short_term:
                percentile = short_term[metric]

                if percentile <= self.config.undervalued_percentile * 100:
                    undervalued_signals.append(
                        {
                            "metric": metric.replace("_percentile", ""),
                            "percentile": percentile,
                            "signal_strength": (
                                self.config.undervalued_percentile * 100 - percentile
                            )
                            / (self.config.undervalued_percentile * 100),
                        },
                    )
                elif percentile >= self.config.overvalued_percentile * 100:
                    overvalued_signals.append(
                        {
                            "metric": metric.replace("_percentile", ""),
                            "percentile": percentile,
                            "signal_strength": (
                                percentile - self.config.overvalued_percentile * 100
                            )
                            / (100 - self.config.overvalued_percentile * 100),
                        },
                    )
                else:
                    neutral_signals.append(
                        {"metric": metric.replace("_percentile", ""), "percentile": percentile},
                    )

        # 计算信号强度
        if undervalued_signals:
            undervalued_strength = float(
                np.mean([float(s["signal_strength"]) for s in undervalued_signals]),
            )
        else:
            undervalued_strength = 0.0

        if overvalued_signals:
            overvalued_strength = float(
                np.mean([float(s["signal_strength"]) for s in overvalued_signals]),
            )
        else:
            overvalued_strength = 0.0

        return {
            "undervalued_signals": undervalued_signals,
            "overvalued_signals": overvalued_signals,
            "neutral_signals": neutral_signals,
            "undervalued_strength": undervalued_strength,
            "overvalued_strength": overvalued_strength,
        }

    def _analyze_fund_behavior(
        self,
        symbol: str,
        fund_flow_data: pd.DataFrame | None,
        current_date: str | None,
    ) -> dict:
        """分析资金行为"""
        if fund_flow_data is None or fund_flow_data.empty:
            return {"net_inflow_ratio": 0, "inflow_trend": "neutral", "behavior_score": 0}

        try:
            # 计算近期资金净流入比例
            recent_data = fund_flow_data.tail(self.config.short_term_days)

            if "net_inflow" in recent_data.columns and "total_volume" in recent_data.columns:
                total_inflow = recent_data["net_inflow"].sum()
                total_volume = recent_data["total_volume"].sum()
                net_inflow_ratio = total_inflow / total_volume if total_volume > 0 else 0
            else:
                net_inflow_ratio = 0

            # 判断资金流入趋势
            if net_inflow_ratio >= self.config.significant_inflow_threshold:
                inflow_trend = "strong_inflow"
                behavior_score = min(
                    net_inflow_ratio / self.config.significant_inflow_threshold * 5,
                    10,
                )
            elif net_inflow_ratio <= self.config.significant_outflow_threshold:
                inflow_trend = "strong_outflow"
                behavior_score = max(
                    net_inflow_ratio / abs(self.config.significant_outflow_threshold) * 5,
                    -10,
                )
            else:
                inflow_trend = "neutral"
                behavior_score = 0

            return {
                "net_inflow_ratio": net_inflow_ratio,
                "inflow_trend": inflow_trend,
                "behavior_score": behavior_score,
            }

        except READONLY_VALUATION_DEVIATION_EXCEPTIONS as e:
            logger.warning("资金行为分析失败: %s", e)
            return {"net_inflow_ratio": 0, "inflow_trend": "neutral", "behavior_score": 0}

    def _calculate_deviation_score(self, deviation_signals: dict, fund_behavior: dict) -> float:
        """计算综合偏差评分"""
        # 基础估值偏差分数
        valuation_score = 0

        # 低估信号加分
        if deviation_signals["undervalued_signals"]:
            undervalued_score = 0
            for signal in deviation_signals["undervalued_signals"]:
                metric = signal["metric"]
                strength = signal["signal_strength"]

                if metric == "pe":
                    undervalued_score += strength * self.config.pe_weight * 10
                elif metric == "pb":
                    undervalued_score += strength * self.config.pb_weight * 10
                elif metric == "ps":
                    undervalued_score += strength * self.config.ps_weight * 10
                elif metric == "pcf":
                    undervalued_score += strength * self.config.pcf_weight * 10

            valuation_score = undervalued_score

        # 高估信号减分
        elif deviation_signals["overvalued_signals"]:
            overvalued_score = 0
            for signal in deviation_signals["overvalued_signals"]:
                metric = signal["metric"]
                strength = signal["signal_strength"]

                if metric == "pe":
                    overvalued_score += strength * self.config.pe_weight * 10
                elif metric == "pb":
                    overvalued_score += strength * self.config.pb_weight * 10
                elif metric == "ps":
                    overvalued_score += strength * self.config.ps_weight * 10
                elif metric == "pcf":
                    overvalued_score += strength * self.config.pcf_weight * 10

            valuation_score = -overvalued_score

        # 资金行为调整
        fund_adjustment = fund_behavior["behavior_score"] * self.config.fund_flow_weight

        # 综合评分
        total_score = valuation_score + fund_adjustment

        # 限制数值范围
        normalized_score = np.clip(
            total_score,
            -self.config.max_deviation_score,
            self.config.max_deviation_score,
        )

        return round(normalized_score, 2)

    def _generate_investment_suggestion(
        self,
        deviation_score: float,
        deviation_signals: dict,
    ) -> dict:
        """生成投资建议"""
        if deviation_score >= 6:
            action = "strong_buy"
            reason = "明显低估，资金流入"
        elif deviation_score >= 3:
            action = "buy"
            reason = "存在低估信号"
        elif deviation_score <= -6:
            action = "strong_sell"
            reason = "明显高估，资金流出"
        elif deviation_score <= -3:
            action = "sell"
            reason = "存在高估风险"
        else:
            action = "hold"
            reason = "估值相对中性"

        return {"action": action, "reason": reason, "score": deviation_score}

    def _calculate_confidence_level(self, deviation_signals: dict, fund_behavior: dict) -> str:
        """计算置信度水平"""
        signal_count = len(deviation_signals["undervalued_signals"]) + len(
            deviation_signals["overvalued_signals"],
        )
        fund_score_abs = abs(fund_behavior["behavior_score"])

        if signal_count >= 3 and fund_score_abs >= 5:
            return "high"
        if signal_count >= 2 and fund_score_abs >= 3:
            return "medium"
        return "low"

    def batch_detect_deviation(self, symbols: list[str], **kwargs: object) -> dict[str, dict[str, object]]:
        """批量检测估值偏差"""
        results: dict[str, dict[str, object]] = {}
        detect_fn = cast(
            Callable[..., dict[str, object]],
            self.detect_valuation_deviation,
        )

        for symbol in symbols:
            try:
                # 约束：不在生产链路内生成任何模拟/随机数据。
                # 调用方需显式传入所需数据（例如 valuation_data / fund_flow_data），
                # 若缺失则 detect_valuation_deviation 内部应返回 no_data / error。
                result = detect_fn(symbol, **kwargs)
                results[symbol] = result
            except READONLY_VALUATION_DEVIATION_EXCEPTIONS as e:
                logger.error("股票 %s 偏差检测失败: %s", symbol, e)
                results[symbol] = {"error": str(e)}

        return results
