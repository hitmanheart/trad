"""统一市场状态接口模块

提供市场状态判断的统一接口,整合多种市场状态判断算法和指标。
作为market_state模块的统一对外接口,提供标准化的市场状态服务。

核心组件:
- UnifiedMarketStateInterface: 统一市场状态接口
- MarketStateConfig: 市场状态配置
- 支持多种市场状态判断算法
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class MarketPhase(Enum):
    """市场阶段枚举"""

    BULL = "bull"  # 牛市
    BEAR = "bear"  # 熊市
    SIDEWAYS = "sideways"  # 横盘
    VOLATILE = "volatile"  # 震荡
    RECOVERY = "recovery"  # 复苏
    DECLINE = "decline"  # 衰退


@dataclass
class MarketStateConfig:
    """市场状态配置"""

    cache_enabled: bool = True
    cache_ttl_seconds: int = 300
    min_data_points: int = 20
    volatility_window: int = 20
    trend_window: int = 50
    volume_window: int = 20
    confidence_threshold: float = 0.7

    @classmethod
    def default(cls) -> "MarketStateConfig":
        """创建默认配置"""
        return cls(
            cache_enabled=True,
            cache_ttl_seconds=300,
            min_data_points=20,
            volatility_window=20,
            trend_window=50,
            volume_window=20,
            confidence_threshold=0.7,
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "cache_enabled": self.cache_enabled,
            "cache_ttl_seconds": self.cache_ttl_seconds,
            "min_data_points": self.min_data_points,
            "volatility_window": self.volatility_window,
            "trend_window": self.trend_window,
            "volume_window": self.volume_window,
            "confidence_threshold": self.confidence_threshold,
        }


@dataclass
class MarketStateResult:
    """市场状态结果"""

    state: str
    confidence: float
    phase: MarketPhase
    indicators: dict[str, float] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)
    details: dict[str, Any] = field(default_factory=dict)

    def is_confident(self, threshold: float = 0.7) -> bool:
        """判断结果是否可信"""
        return self.confidence >= threshold

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "state": self.state,
            "confidence": self.confidence,
            "phase": self.phase.value,
            "indicators": self.indicators,
            "timestamp": self.timestamp.isoformat(),
            "details": self.details,
        }


class UnifiedMarketStateInterface:
    """统一市场状态接口"""

    def __init__(self, config: MarketStateConfig | None = None):
        """初始化接口"""
        self.config = config or MarketStateConfig()
        self._cache: dict[str, MarketStateResult] = {}
        self._algorithms: dict[str, Any] = {}  # 算法函数字典
        self._register_algorithms()
        logger.info("统一市场状态接口初始化完成")

    def _register_algorithms(self) -> None:
        """注册算法"""
        self._algorithms = {
            "technical": self._technical_analysis,
            "volatility": self._volatility_analysis,
            "trend": self._trend_analysis,
            "volume": self._volume_analysis,
            "composite": self._composite_analysis,
        }

    def analyze_market_state(
        self,
        data: pd.DataFrame,
        algorithm: str = "composite",
    ) -> MarketStateResult:
        """分析市场状态"""
        # 验证数据
        if not self._validate_data(data):
            return MarketStateResult(
                state="unknown",
                confidence=0.0,
                phase=MarketPhase.SIDEWAYS,
                details={"error": "数据验证失败"},
            )

        # 检查缓存
        cache_key = self._generate_cache_key(data, algorithm)
        if self.config.cache_enabled and cache_key in self._cache:
            cached_result = self._cache[cache_key]
            if self._is_cache_valid(cached_result):
                logger.debug(f"使用缓存的市场状态结果: {cached_result.state}")
                return cached_result
        # 执行分析
        try:
            if algorithm not in self._algorithms:
                logger.warning(f"未知的分析算法: {algorithm}, 使用默认算法: composite")
                algorithm = "composite"

            result = self._algorithms[algorithm](data)

            # 缓存结果
            if self.config.cache_enabled:
                self._cache[cache_key] = result

            logger.info(f"市场状态分析完成: {result.state} (置信度: {result.confidence:.2f})")
            return result
        except Exception as e:
            logger.error(f"市场状态分析失败: {e}")
            return MarketStateResult(
                state="error",
                confidence=0.0,
                phase=MarketPhase.SIDEWAYS,
                details={"error": str(e)},
            )

    def _validate_data(self, data: pd.DataFrame) -> bool:
        """验证数据"""
        if data.empty:
            logger.warning("输入数据为空")
            return False
        required_columns = ["open", "high", "low", "close"]
        missing_columns = [col for col in required_columns if col not in data.columns]
        if missing_columns:
            logger.warning(f"缺少必要的数据列: {missing_columns}")
            return False

        if len(data) < self.config.min_data_points:
            logger.warning(f"数据点不足, 需要至少{self.config.min_data_points}个数据点")
            return False

        return True

    def _generate_cache_key(self, data: pd.DataFrame, algorithm: str) -> str:
        """生成缓存键"""
        # 使用数据的哈希值和算法名称生成缓存键
        data_hash = hash(tuple(data.tail(10)["close"].values))
        return f"{algorithm}_{data_hash}_{len(data)}"

    def _is_cache_valid(self, result: MarketStateResult) -> bool:
        """检查缓存是否有效"""
        if not self.config.cache_enabled:
            return False
        time_diff = datetime.now() - result.timestamp
        return time_diff.total_seconds() < self.config.cache_ttl_seconds

    def _technical_analysis(self, data: pd.DataFrame) -> MarketStateResult:
        """技术分析"""
        # 计算技术指标
        indicators = {}

        # 移动平均线
        ma_short = data["close"].rolling(window=10).mean().iloc[-1]  # type: ignore
        ma_long = data["close"].rolling(window=30).mean().iloc[-1]  # type: ignore
        current_price = data["close"].iloc[-1]

        indicators["ma_short"] = ma_short
        indicators["ma_long"] = ma_long

        # 判断趋势
        if current_price > ma_short > ma_long:
            state = "bullish"
            phase = MarketPhase.BULL
            confidence = 0.8
        elif current_price < ma_short < ma_long:
            state = "bearish"
            phase = MarketPhase.BEAR
            confidence = 0.8
        else:
            state = "neutral"
            phase = MarketPhase.SIDEWAYS
            confidence = 0.6
        return MarketStateResult(
            state=state,
            confidence=confidence,
            phase=phase,
            indicators=indicators,
        )

    def _volatility_analysis(self, data: pd.DataFrame) -> MarketStateResult:
        """波动率分析算法"""
        returns = data["close"].pct_change().dropna()
        volatility = returns.rolling(window=self.config.volatility_window).std().iloc[-1]
        indicators = {"volatility": volatility}

        # 基于波动率判断市场状态
        if volatility > 0.03:
            state = "high_volatility"
            phase = MarketPhase.VOLATILE
            confidence = 0.85
        elif volatility > 0.015:
            state = "medium_volatility"
            phase = MarketPhase.SIDEWAYS
            confidence = 0.75
        else:
            state = "low_volatility"
            phase = MarketPhase.SIDEWAYS
            confidence = 0.65
        return MarketStateResult(
            state=state,
            confidence=confidence,
            phase=phase,
            indicators=indicators,
        )

    def _trend_analysis(self, data: pd.DataFrame) -> MarketStateResult:
        """趋势分析"""
        # 计算趋势指标
        close_prices = data["close"]

        # 线性回归斜率
        y = close_prices.values
        # 简单的趋势计算
        slope = (y[-1] - y[0]) / len(y)
        trend_strength = abs(slope) / y[0]
        indicators = {"slope": slope, "trend_strength": trend_strength}

        # 基于趋势判断市场状态
        if trend_strength > 0.001 and slope > 0:
            state = "uptrend"
            phase = MarketPhase.BULL
            confidence = min(0.9, 0.6 + trend_strength * 100)
        elif trend_strength > 0.001 and slope < 0:
            state = "downtrend"
            phase = MarketPhase.BEAR
            confidence = min(0.9, 0.6 + trend_strength * 100)
        else:
            state = "sideways"
            phase = MarketPhase.SIDEWAYS
            confidence = 0.7

        return MarketStateResult(
            state=state,
            confidence=confidence,
            phase=phase,
            indicators=indicators,
        )

    def _volume_analysis(self, data: pd.DataFrame) -> MarketStateResult:
        """成交量分析算法"""
        if "volume" not in data.columns:
            # 如果没有成交量数据,返回中性结果
            return MarketStateResult(
                state="unknown",
                confidence=0.3,
                phase=MarketPhase.SIDEWAYS,
                details={"error": "缺少成交量数据"},
            )

        # 计算成交量指标
        volume_ma = data["volume"].rolling(window=self.config.volume_window).mean()
        current_volume = data["volume"].iloc[-1]
        avg_volume = volume_ma.iloc[-1]  # type: ignore
        volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1.0
        indicators = {"volume_ratio": volume_ratio, "avg_volume": avg_volume}

        # 基于成交量判断市场状态
        if volume_ratio > 2.0:
            state = "high_volume"
            phase = MarketPhase.VOLATILE
            confidence = 0.8
        elif volume_ratio > 1.5:
            state = "increased_volume"
            phase = MarketPhase.RECOVERY
            confidence = 0.7
        elif volume_ratio < 0.5:
            state = "low_volume"
            phase = MarketPhase.DECLINE
            confidence = 0.6
        else:
            state = "normal_volume"
            phase = MarketPhase.SIDEWAYS
            confidence = 0.65
        return MarketStateResult(
            state=state,
            confidence=confidence,
            phase=phase,
            indicators=indicators,
        )

    def _composite_analysis(self, data: pd.DataFrame) -> MarketStateResult:
        """复合分析算法"""
        # 运行所有子算法
        technical_result = self._technical_analysis(data)
        volatility_result = self._volatility_analysis(data)
        trend_result = self._trend_analysis(data)
        volume_result = self._volume_analysis(data)
        # 合并指标
        all_indicators = {}
        for result in [technical_result, volatility_result, trend_result, volume_result]:
            all_indicators.update(result.indicators)
        # 综合判断逻辑
        confidence_scores = [
            technical_result.confidence,
            volatility_result.confidence,
            trend_result.confidence,
            volume_result.confidence,
        ]
        avg_confidence = sum(confidence_scores) / len(confidence_scores)

        # 基于多个结果的综合判断
        bullish_signals = sum(
            1 for r in [technical_result, trend_result] if r.state in ["bullish", "uptrend"]
        )
        bearish_signals = sum(
            1 for r in [technical_result, trend_result] if r.state in ["bearish", "downtrend"]
        )

        if bullish_signals >= 2:
            final_state = "bullish"
            final_phase = MarketPhase.BULL
        elif bearish_signals >= 2:
            final_state = "bearish"
            final_phase = MarketPhase.BEAR
        elif volatility_result.state == "high_volatility":
            final_state = "volatile"
            final_phase = MarketPhase.VOLATILE
        else:
            final_state = "neutral"
            final_phase = MarketPhase.SIDEWAYS

        return MarketStateResult(
            state=final_state,
            confidence=avg_confidence,
            phase=final_phase,
            indicators=all_indicators,
            details={
                "sub_results": {
                    "technical": technical_result.state,
                    "volatility": volatility_result.state,
                    "trend": trend_result.state,
                    "volume": volume_result.state,
                },
            },
        )

    def batch_analyze(
        self,
        datasets: list[pd.DataFrame],
        algorithm: str = "composite",
    ) -> list[MarketStateResult]:
        """批量分析市场状态"""
        results = []
        for i, data in enumerate(datasets):
            try:
                result = self.analyze_market_state(data, algorithm)
                results.append(result)
            except Exception as e:
                logger.error(f"批量分析第{i + 1}个数据集失败: {e}")
                results.append(
                    MarketStateResult(
                        state="error",
                        confidence=0.0,
                        phase=MarketPhase.SIDEWAYS,
                        details={"error": str(e)},
                    ),
                )
        logger.info(f"批量市场状态分析完成,处理了{len(datasets)}个数据集")
        return results

    def get_supported_algorithms(self) -> list[str]:
        """获取支持的算法列表"""
        return list(self._algorithms.keys())

    def clear_cache(self) -> None:
        """清空缓存"""
        self._cache.clear()
        logger.info("市场状态分析缓存已清空")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典

        """
        valid_cache_count = sum(
            1 for result in self._cache.values() if self._is_cache_valid(result)
        )
        return {
            "total_cached": len(self._cache),
            "valid_cached": valid_cache_count,
            "cache_enabled": self.config.cache_enabled,
            "cache_ttl": self.config.cache_ttl_seconds,
        }


# ==================== 工厂函数 ====================
def create_market_state_interface(
    config: MarketStateConfig | None = None,
) -> UnifiedMarketStateInterface:
    """创建市场状态接口实例"""
    return UnifiedMarketStateInterface(config)


# ==================== 导出接口 ====================
__all__ = [
    "MarketPhase",
    "MarketStateConfig",
    "MarketStateResult",
    "UnifiedMarketStateInterface",
    "create_market_state_interface",
]
