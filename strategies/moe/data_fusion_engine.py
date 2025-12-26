#!/usr/bin/env python3
"""多源数据融合引擎
整合技术面、基本面和新闻数据，为MoE系统提供统一的特征融合服务
"""

import logging
from datetime import datetime
from typing import Any

import numpy as np

from .news_data_monitor import NewsDataQualityMonitor

logger = logging.getLogger(__name__)


class DataFusionEngine:
    """多源数据融合引擎

    负责融合技术面、基本面和新闻特征数据，提供统一的特征输出
    """

    def __init__(self, config: dict[str, Any]):
        """初始化数据融合引擎

        Args:
            config: 配置字典，包含融合参数和质量监控配置

        """
        self.config = config
        self.news_monitor = NewsDataQualityMonitor(config.get("news_monitor", {}))

        # 融合权重配置
        default_weights = {"technical": 0.5, "fundamental": 0.3, "news": 0.2}
        weights_cfg = config.get("data_source_weights") or config.get("fusion_weights", {})
        self.fusion_weights: dict[str, float] = (
            {k: float(v) for k, v in weights_cfg.items()}
            if weights_cfg
            else default_weights
        )

        # 数据源优先级
        priority_cfg = config.get("source_priority", ["technical", "fundamental", "news"])
        self.source_priority: list[str] = list(priority_cfg)

        # 降级策略配置
        self.fallback_enabled = config.get("fallback_enabled", True)
        self.min_sources_required = config.get("min_sources_required", 2)

        logger.info(f"数据融合引擎初始化完成，融合权重: {self.fusion_weights}")

    def fuse_features(
        self,
        technical_features: dict[str, Any],
        fundamental_features: dict[str, Any],
        news_features: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """融合多源特征数据

        Args:
            technical_features: 技术面特征数据
            fundamental_features: 基本面特征数据
            news_features: 新闻特征数据（可选）

        Returns:
            融合后的特征数据字典

        """
        try:
            # 初始化融合结果
            fused_features: dict[str, Any] = {
                "technical": technical_features,
                "fundamental": fundamental_features,
                "fusion_timestamp": datetime.now().isoformat(),
                "fusion_metadata": {
                    "engine_version": "1.0.0",
                    "fusion_method": "weighted_average",
                },
            }

            # 验证必需数据源
            available_sources: list[str] = []
            if technical_features:
                available_sources.append("technical")
            if fundamental_features:
                available_sources.append("fundamental")

            # 检查新闻数据质量
            news_quality_passed: bool = False
            if news_features:
                news_quality_passed = self.news_monitor.should_use_news_data(news_features)
                if news_quality_passed:
                    fused_features["news"] = news_features
                    available_sources.append("news")
                    logger.info("新闻数据质量检查通过，已纳入融合")
                else:
                    logger.warning("新闻数据质量不足，使用降级策略")

            # 更新数据源列表
            fused_features["data_sources"] = available_sources
            fused_features["news_quality_passed"] = news_quality_passed

            # 检查是否满足最小数据源要求
            if len(available_sources) < self.min_sources_required:
                if self.fallback_enabled:
                    logger.warning(
                        f"可用数据源不足 ({len(available_sources)} < "
                        f"{self.min_sources_required})，启用降级策略",
                    )
                    return self._apply_fallback_strategy(fused_features, available_sources)
                raise ValueError(
                    f"可用数据源不足，需要至少 {self.min_sources_required} 个数据源",
                )

            # 执行特征融合
            fused_features.update(
                self._perform_feature_fusion(
                    technical_features,
                    fundamental_features,
                    news_features if news_quality_passed else None,
                    available_sources,
                )
            )

            # 添加融合统计信息
            fused_features["fusion_stats"] = self._calculate_fusion_stats(
                technical_features,
                fundamental_features,
                news_features if news_quality_passed else None,
            )

            fused_features["quality_metrics"] = {
                "technical_quality": float(technical_features.get("quality_score", 1.0))
                if isinstance(technical_features, dict)
                else 1.0,
                "fundamental_quality": float(fundamental_features.get("quality_score", 1.0))
                if isinstance(fundamental_features, dict)
                else 1.0,
                "news_quality": float(news_features.get("quality_score", 0.0))
                if isinstance(news_features, dict)
                else 0.0,
                "news_quality_passed": news_quality_passed,
            }
            quality_values: list[float] = [
                float(fused_features["quality_metrics"]["technical_quality"]),
                float(fused_features["quality_metrics"]["fundamental_quality"]),
            ]
            if news_features is not None:
                quality_values.append(float(fused_features["quality_metrics"]["news_quality"]))
            fused_features["quality_metrics"]["overall_quality"] = float(np.mean(quality_values))

            logger.info(f"特征融合完成，使用数据源: {available_sources}")
            return fused_features

        except Exception as e:
            logger.error(f"特征融合过程中发生错误: {e}")
            # 返回降级结果
            return self._create_emergency_fallback(technical_features, fundamental_features)

    def _perform_feature_fusion(
        self,
        technical_features: dict[str, Any],
        fundamental_features: dict[str, Any],
        news_features: dict[str, Any] | None,
        available_sources: list[str],
    ) -> dict[str, Any]:
        """执行实际的特征融合计算

        Args:
            technical_features: 技术面特征
            fundamental_features: 基本面特征
            news_features: 新闻特征（可选）
            available_sources: 可用数据源列表

        Returns:
            融合后的特征字典

        """
        fusion_result: dict[str, Any] = {}

        # 动态调整权重
        adjusted_weights = self._adjust_fusion_weights(available_sources)
        fusion_result["adjusted_weights"] = adjusted_weights
        fusion_result["source_weights"] = adjusted_weights.copy()

        # 提取数值特征进行融合
        technical_signals = self._extract_numerical_features(technical_features, "technical")
        fundamental_signals = self._extract_numerical_features(fundamental_features, "fundamental")
        news_signals = (
            self._extract_numerical_features(news_features, "news") if news_features else {}
        )

        # 执行加权融合
        fused_signals = {}
        all_signal_keys = (
            set(technical_signals.keys())
            | set(fundamental_signals.keys())
            | set(news_signals.keys())
        )

        for signal_key in all_signal_keys:
            signal_values = []
            signal_weights = []

            # 收集各数据源的信号值
            if signal_key in technical_signals and "technical" in available_sources:
                signal_values.append(technical_signals[signal_key])
                signal_weights.append(adjusted_weights.get("technical", 0))

            if signal_key in fundamental_signals and "fundamental" in available_sources:
                signal_values.append(fundamental_signals[signal_key])
                signal_weights.append(adjusted_weights.get("fundamental", 0))

            if signal_key in news_signals and "news" in available_sources:
                signal_values.append(news_signals[signal_key])
                signal_weights.append(adjusted_weights.get("news", 0))

            # 计算加权平均
            if signal_values and signal_weights:
                weighted_sum = sum(
                    v * w for v, w in zip(signal_values, signal_weights, strict=False)
                )
                weight_sum = sum(signal_weights)
                fused_signals[signal_key] = weighted_sum / weight_sum if weight_sum > 0 else 0

        fusion_result["fused_signals"] = fused_signals

        # 计算综合信号强度
        if fused_signals:
            signal_values = list(fused_signals.values())
            fusion_result["composite_signal_strength"] = np.mean(signal_values)
            fusion_result["signal_volatility"] = (
                np.std(signal_values) if len(signal_values) > 1 else 0
            )
            fusion_result["signal_count"] = len(signal_values)

        return fusion_result

    def _extract_numerical_features(
        self,
        features: dict[str, Any] | None,
        source_type: str,
    ) -> dict[str, float]:
        """从特征字典中提取数值特征

        Args:
            features: 特征字典
            source_type: 数据源类型

        Returns:
            数值特征字典

        """
        if not features:
            return {}

        numerical_features = {}

        # 根据数据源类型提取相应的数值特征
        if source_type == "technical":
            # 技术面特征提取
            for key, value in features.items():
                if isinstance(value, (int, float)) and not np.isnan(value):
                    numerical_features[f"tech_{key}"] = float(value)
                elif isinstance(value, dict) and "signal" in value:
                    numerical_features[f"tech_{key}_signal"] = float(value["signal"])

        elif source_type == "fundamental":
            # 基本面特征提取
            for key, value in features.items():
                if isinstance(value, (int, float)) and not np.isnan(value):
                    numerical_features[f"fund_{key}"] = float(value)
                elif isinstance(value, dict) and "score" in value:
                    numerical_features[f"fund_{key}_score"] = float(value["score"])

        elif source_type == "news":
            # 新闻特征提取
            for key, value in features.items():
                if isinstance(value, (int, float)) and not np.isnan(value):
                    numerical_features[f"news_{key}"] = float(value)
                elif isinstance(value, dict):
                    if "sentiment_score" in value:
                        numerical_features[f"news_{key}_sentiment"] = float(
                            value["sentiment_score"],
                        )
                    if "importance" in value:
                        numerical_features[f"news_{key}_importance"] = float(value["importance"])

        return numerical_features

    def _adjust_fusion_weights(self, available_sources: list[str]) -> dict[str, float]:
        """根据可用数据源动态调整融合权重

        Args:
            available_sources: 可用数据源列表

        Returns:
            调整后的权重字典

        """
        adjusted_weights: dict[str, float] = {}
        total_original_weight: float = 0.0

        # 计算可用数据源的原始权重总和
        for source in available_sources:
            if source in self.fusion_weights:
                total_original_weight += self.fusion_weights[source]

        # 重新分配权重，确保总和为1
        if total_original_weight > 0:
            for source in available_sources:
                if source in self.fusion_weights:
                    adjusted_weights[source] = self.fusion_weights[source] / total_original_weight
        else:
            # 如果没有预设权重，平均分配
            weight_per_source = 1.0 / len(available_sources)
            for source in available_sources:
                adjusted_weights[source] = weight_per_source

        logger.debug(f"权重调整: 原始={self.fusion_weights}, 调整后={adjusted_weights}")
        return adjusted_weights

    def _calculate_fusion_stats(
        self,
        technical_features: dict[str, Any],
        fundamental_features: dict[str, Any],
        news_features: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """计算融合统计信息

        Args:
            technical_features: 技术面特征
            fundamental_features: 基本面特征
            news_features: 新闻特征（可选）

        Returns:
            融合统计信息字典

        """
        stats: dict[str, float] = {
            "technical_feature_count": float(len(technical_features)) if technical_features else 0.0,
            "fundamental_feature_count": float(len(fundamental_features)) if fundamental_features else 0.0,
            "news_feature_count": float(len(news_features)) if news_features else 0.0,
            "total_feature_count": 0.0,
        }

        stats["total_feature_count"] = (
            stats["technical_feature_count"]
            + stats["fundamental_feature_count"]
            + stats["news_feature_count"]
        )

        # 计算数据源覆盖率
        total_possible_sources = 3
        actual_sources = sum(
            1
            for count in [
                stats["technical_feature_count"],
                stats["fundamental_feature_count"],
                stats["news_feature_count"],
            ]
            if count > 0
        )

        stats["source_coverage_rate"] = float(actual_sources) / float(total_possible_sources)

        return stats

    def _apply_fallback_strategy(
        self, fused_features: dict[str, Any], available_sources: list[str]
    ) -> dict[str, Any]:
        """应用降级策略

        Args:
            fused_features: 当前融合特征
            available_sources: 可用数据源列表

        Returns:
            降级后的特征字典

        """
        logger.warning("应用降级策略：仅使用技术面和基本面数据")

        # 移除新闻数据源
        if "news" in available_sources:
            available_sources.remove("news")

        fused_features["data_sources"] = available_sources
        fused_features["fallback_applied"] = True
        fused_features["fallback_reason"] = "insufficient_data_sources"

        # 重新执行融合（仅使用技术面和基本面）
        if len(available_sources) >= 1:
            technical_features = fused_features.get("technical", {})
            fundamental_features = fused_features.get("fundamental", {})

            fusion_result = self._perform_feature_fusion(
                technical_features,
                fundamental_features,
                None,
                available_sources,
            )
            fused_features.update(fusion_result)

        metrics = fused_features.setdefault("quality_metrics", {})
        metrics.setdefault("news_quality_passed", False)
        qualities = [
            metrics.get("technical_quality", 1.0),
            metrics.get("fundamental_quality", 1.0),
        ]
        metrics["overall_quality"] = float(np.mean(qualities))

        return fused_features

    def _create_emergency_fallback(
        self, technical_features: dict[str, Any], fundamental_features: dict[str, Any]
    ) -> dict[str, Any]:
        """创建紧急降级结果

        Args:
            technical_features: 技术面特征
            fundamental_features: 基本面特征

        Returns:
            紧急降级特征字典

        """
        logger.error("创建紧急降级结果")

        return {
            "technical": technical_features,
            "fundamental": fundamental_features,
            "data_sources": ["technical", "fundamental"],
            "source_weights": {"technical": 0.5, "fundamental": 0.5},
            "emergency_fallback": True,
            "fusion_timestamp": datetime.now().isoformat(),
            "fusion_metadata": {
                "engine_version": "1.0.0",
                "fusion_method": "emergency_fallback",
            },
            "fused_signals": {},
            "composite_signal_strength": 0.0,
            "signal_volatility": 0.0,
            "signal_count": 0,
            "quality_metrics": {
                "technical_quality": float(technical_features.get("quality_score", 1.0))
                if isinstance(technical_features, dict)
                else 1.0,
                "fundamental_quality": float(fundamental_features.get("quality_score", 1.0))
                if isinstance(fundamental_features, dict)
                else 1.0,
                "news_quality": 0.0,
                "news_quality_passed": False,
                "overall_quality": float(
                    np.mean(
                        [
                            float(technical_features.get("quality_score", 1.0))
                            if isinstance(technical_features, dict)
                            else 1.0,
                            float(fundamental_features.get("quality_score", 1.0))
                            if isinstance(fundamental_features, dict)
                            else 1.0,
                        ]
                    )
                ),
            },
        }

    def get_fusion_health_report(self) -> dict[str, Any]:
        """获取融合引擎健康状态报告

        Returns:
            健康状态报告字典

        """
        return {
            "engine_status": "healthy",
            "config_version": self.config.get("version", "1.0.0"),
            "fusion_weights": self.fusion_weights,
            "source_priority": self.source_priority,
            "fallback_enabled": self.fallback_enabled,
            "min_sources_required": self.min_sources_required,
            "news_monitor_threshold": self.news_monitor.quality_threshold,
            "timestamp": datetime.now().isoformat(),
        }
