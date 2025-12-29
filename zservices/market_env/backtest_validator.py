#!/usr/bin/env python3
"""
MarketEnvJudge 回测验证器
基于历史数据验证市场环境判断模型的准确性，支持多版本对比和性能评估。
核心功能：1. 历史数据回测 - 使用历史市场数据验证模型准确性
2. 多版本对比 - 对比不同模型版本的性能表现
3. 时间序列分析 - 分析模型在不同时间段的表现
4. 统计显著性检验 - 验证性能差异的统计显著性
设计原则：- 复用现有回测基础设施
- 支持多种验证策略（时间窗口、交叉验证等）- 提供详细的性能分析报告
- 支持并行回测提升效率
"""

import logging
import multiprocessing as mp
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict

import numpy as np
import pandas as pd
from scipy import stats

from share.contracts.market_env_contracts import (
    MarketEnvJudgeOutputContract,
)
from share.types.market_environment_types import MarketEnvironment, TrendDirection, VolatilityState
from zservices.market_env.accuracy_monitor import AccuracyRecord
from zservices.market_env.model_management import ModelRegistry

logger = logging.getLogger(__name__)


class _ErrorPatternStats(TypedDict):
    count: int
    avg_confidence: float
    confidences: list[float]


class _CommonErrorEntry(TypedDict):
    error_pattern: tuple[str, str, str]
    count: int
    avg_confidence: float
    frequency: float


class _HourlyRecord(TypedDict):
    correct: bool
    confidence: float


@dataclass
class BacktestConfig:
    """回测配置"""

    start_date: datetime
    end_date: datetime
    validation_strategy: str = "time_series"  # time_series, cross_validation, monte_carlo
    time_window_hours: int = 24  # 验证时间窗口
    cross_validation_folds: int = 5  # 交叉验证折数
    monte_carlo_iterations: int = 1000  # 蒙特卡洛迭代次数
    parallel_workers: int = 4  # 并行工作进程数
    confidence_level: float = 0.95  # 置信水平
    min_samples_per_fold: int = 100  # 每折最小样本数


@dataclass
class BacktestResult:
    """回测结果"""

    model_version: str
    config: BacktestConfig

    # 基础性能指标
    total_predictions: int
    overall_accuracy: float
    environment_accuracy: float
    trend_accuracy: float
    volatility_accuracy: float

    # 统计指标
    accuracy_std: float
    accuracy_confidence_interval: tuple[float, float]

    # 时间序列分析
    daily_accuracy: dict[str, float]
    weekly_accuracy: dict[str, float]
    monthly_accuracy: dict[str, float]

    # 分环境性能
    environment_performance: dict[str, dict[str, float]]

    # 置信度分析
    confidence_vs_accuracy: dict[str, dict[str, float]]

    # 错误分析
    confusion_matrix: dict[str, dict[str, int]]
    common_errors: list[dict[str, Any]]

    # 性能趋势
    performance_trend: list[dict[str, Any]]

    # 统计检验结果
    statistical_tests: dict[str, Any]


@dataclass
class ModelComparisonResult:
    """模型对比结果"""

    baseline_version: str
    comparison_version: str

    # 性能对比
    accuracy_improvement: float
    statistical_significance: bool
    p_value: float
    effect_size: float

    # 详细对比
    metric_comparison: dict[str, dict[str, float]]

    # 推荐结论
    recommendation: str
    confidence_level: float


class MarketEnvBacktestValidator:
    """MarketEnvJudge 回测验证器"""

    def __init__(
        self,
        model_registry: ModelRegistry,
        data_source: Any,  # 历史数据源
        config: dict[str, Any] | None = None,
    ):
        self.model_registry = model_registry
        self.data_source = data_source
        self.config = config or {}

        # 配置参数
        self.default_workers = self.config.get("default_workers", min(4, mp.cpu_count()))
        self.cache_dir = Path(self.config.get("cache_dir", "cache/backtest"))
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        logger.info("MarketEnvBacktestValidator 初始化完成")

    def run_backtest(self, model_version: str, config: BacktestConfig) -> BacktestResult:
        """运行单个模型的回测"""
        logger.info(f"开始回测模型版本 {model_version}")

        # 加载模型
        model = self._load_model(model_version)
        if not model:
            raise ValueError(f"无法加载模型版本: {model_version}")

        # 准备历史数据
        historical_data = self._prepare_historical_data(config.start_date, config.end_date)
        if historical_data.empty:
            raise ValueError("历史数据为空")

        # 根据验证策略执行回测
        if config.validation_strategy == "time_series":
            results = self._run_time_series_validation(model, historical_data, config)
        elif config.validation_strategy == "cross_validation":
            results = self._run_cross_validation(model, historical_data, config)
        elif config.validation_strategy == "monte_carlo":
            results = self._run_monte_carlo_validation(model, historical_data, config)
        else:
            raise ValueError(f"不支持的验证策略: {config.validation_strategy}")

        # 生成回测报告
        backtest_result = self._generate_backtest_result(model_version, config, results)

        logger.info(f"回测完成: {model_version}, 整体准确性 {backtest_result.overall_accuracy:.2%}")
        return backtest_result

    def compare_models(
        self, baseline_version: str, comparison_version: str, config: BacktestConfig
    ) -> ModelComparisonResult:
        """对比两个模型版本的性能"""
        logger.info(f"开始模型对比 {baseline_version} vs {comparison_version}")

        # 运行两个模型的回测
        baseline_result = self.run_backtest(baseline_version, config)
        comparison_result = self.run_backtest(comparison_version, config)

        # 计算性能差异
        accuracy_improvement = comparison_result.overall_accuracy - baseline_result.overall_accuracy

        # 统计显著性检验
        baseline_accuracies = list(baseline_result.daily_accuracy.values())
        comparison_accuracies = list(comparison_result.daily_accuracy.values())

        if len(baseline_accuracies) > 1 and len(comparison_accuracies) > 1:
            _, p_value = stats.ttest_ind(comparison_accuracies, baseline_accuracies)
            statistical_significance = p_value < (1 - config.confidence_level)
            effect_size = self._calculate_effect_size(baseline_accuracies, comparison_accuracies)
        else:
            p_value = 1.0
            statistical_significance = False
            effect_size = 0.0

        # 生成推荐结论
        recommendation = self._generate_recommendation(
            accuracy_improvement, statistical_significance, effect_size
        )

        # 详细指标对比
        metric_comparison = {
            "overall_accuracy": {
                "baseline": baseline_result.overall_accuracy,
                "comparison": comparison_result.overall_accuracy,
                "improvement": accuracy_improvement,
            },
            "environment_accuracy": {
                "baseline": baseline_result.environment_accuracy,
                "comparison": comparison_result.environment_accuracy,
                "improvement": (
                    comparison_result.environment_accuracy - baseline_result.environment_accuracy
                ),
            },
            "trend_accuracy": {
                "baseline": baseline_result.trend_accuracy,
                "comparison": comparison_result.trend_accuracy,
                "improvement": comparison_result.trend_accuracy - baseline_result.trend_accuracy,
            },
            "volatility_accuracy": {
                "baseline": baseline_result.volatility_accuracy,
                "comparison": comparison_result.volatility_accuracy,
                "improvement": (
                    comparison_result.volatility_accuracy - baseline_result.volatility_accuracy
                ),
            },
        }

        comparison_result_obj = ModelComparisonResult(
            baseline_version=baseline_version,
            comparison_version=comparison_version,
            accuracy_improvement=accuracy_improvement,
            statistical_significance=statistical_significance,
            p_value=p_value,
            effect_size=effect_size,
            metric_comparison=metric_comparison,
            recommendation=recommendation,
            confidence_level=config.confidence_level,
        )

        logger.info(
            f"模型对比完成: 准确率提升{accuracy_improvement:.2%}, "
            f"统计显著性 {statistical_significance}"
        )
        return comparison_result_obj

    def _load_model(self, model_version: str) -> Any | None:
        """加载指定版本的模型"""
        try:
            # 这里应该调用模型注册表加载模型
            # 由于具体实现依赖于模型管理系统，这里返回模拟对象
            logger.info(f"加载模型版本: {model_version}")
            return {"version": model_version, "loaded": True}
        except Exception as e:
            logger.error(f"加载模型失败: {model_version}, 错误: {e}")
            return None

    def _prepare_historical_data(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """准备历史数据"""
        try:
            # 这里应该从数据源加载历史数据
            # 包括市场数据、实际环境标签等
            logger.info(f"准备历史数据: {start_date} 到 {end_date}")

            # 模拟历史数据
            date_range = pd.date_range(start=start_date, end=end_date, freq="H")
            data = pd.DataFrame(
                {
                    "timestamp": date_range,
                    "actual_environment": np.random.choice(
                        np.array(list(MarketEnvironment), dtype=object), len(date_range)
                    ),
                    "actual_trend": np.random.choice(
                        np.array(list(TrendDirection), dtype=object), len(date_range)
                    ),
                    "actual_volatility": np.random.choice(
                        np.array(list(VolatilityState), dtype=object), len(date_range)
                    ),
                    # 其他特征数据...
                }
            )

            return data
        except Exception as e:
            logger.error(f"准备历史数据失败: {e}")
            return pd.DataFrame()

    def _run_time_series_validation(
        self, model: Any, historical_data: pd.DataFrame, config: BacktestConfig
    ) -> list[AccuracyRecord]:
        """运行时间序列验证"""
        logger.info("执行时间序列验证")

        results = []

        # 按时间窗口滑动验证
        for i in range(
            0, len(historical_data) - config.time_window_hours, config.time_window_hours
        ):
            window_data = historical_data.iloc[i : i + config.time_window_hours]

            # 对每个时间点进行预测
            for _, row in window_data.iterrows():
                prediction = self._predict_with_model(model, row)

                accuracy_record = AccuracyRecord(
                    timestamp=row["timestamp"],
                    predicted_environment=prediction.environment,
                    actual_environment=row["actual_environment"],
                    predicted_trend=prediction.trend_direction,
                    actual_trend=row["actual_trend"],
                    predicted_volatility=prediction.volatility_state,
                    actual_volatility=row["actual_volatility"],
                    confidence=prediction.confidence,
                    prediction_latency_ms=prediction.processing_time_ms or 0.0,
                    model_version=model["version"],
                    market_session="backtest",
                )

                results.append(accuracy_record)

        return results

    def _run_cross_validation(
        self, model: Any, historical_data: pd.DataFrame, config: BacktestConfig
    ) -> list[AccuracyRecord]:
        """运行交叉验证"""
        logger.info(f"执行 {config.cross_validation_folds} 折交叉验证")

        results = []
        fold_size = len(historical_data) // config.cross_validation_folds

        for fold in range(config.cross_validation_folds):
            start_idx = fold * fold_size
            end_idx = (
                start_idx + fold_size
                if fold < config.cross_validation_folds - 1
                else len(historical_data)
            )

            fold_data = historical_data.iloc[start_idx:end_idx]

            if len(fold_data) < config.min_samples_per_fold:
                logger.warning(f"第{fold + 1} 折样本数不足: {len(fold_data)}")
                continue

            # 对折内数据进行预测
            for _, row in fold_data.iterrows():
                prediction = self._predict_with_model(model, row)

                accuracy_record = AccuracyRecord(
                    timestamp=row["timestamp"],
                    predicted_environment=prediction.environment,
                    actual_environment=row["actual_environment"],
                    predicted_trend=prediction.trend_direction,
                    actual_trend=row["actual_trend"],
                    predicted_volatility=prediction.volatility_state,
                    actual_volatility=row["actual_volatility"],
                    confidence=prediction.confidence,
                    prediction_latency_ms=prediction.processing_time_ms or 0.0,
                    model_version=model["version"],
                    market_session=f"cv_fold_{fold + 1}",
                )

                results.append(accuracy_record)

        return results

    def _run_monte_carlo_validation(
        self, model: Any, historical_data: pd.DataFrame, config: BacktestConfig
    ) -> list[AccuracyRecord]:
        """运行蒙特卡洛验证"""
        logger.info(f"执行蒙特卡洛验证: {config.monte_carlo_iterations} 次迭代")

        results = []

        for iteration in range(config.monte_carlo_iterations):
            # 随机采样数据
            sample_size = min(1000, len(historical_data))  # 限制样本大小
            sampled_data = historical_data.sample(n=sample_size, replace=True)

            # 对采样数据进行预测
            for _, row in sampled_data.iterrows():
                prediction = self._predict_with_model(model, row)

                accuracy_record = AccuracyRecord(
                    timestamp=row["timestamp"],
                    predicted_environment=prediction.environment,
                    actual_environment=row["actual_environment"],
                    predicted_trend=prediction.trend_direction,
                    actual_trend=row["actual_trend"],
                    predicted_volatility=prediction.volatility_state,
                    actual_volatility=row["actual_volatility"],
                    confidence=prediction.confidence,
                    prediction_latency_ms=prediction.processing_time_ms or 0.0,
                    model_version=model["version"],
                    market_session=f"mc_iter_{iteration + 1}",
                )

                results.append(accuracy_record)

        return results

    def _predict_with_model(self, model: Any, data_row: pd.Series) -> MarketEnvJudgeOutputContract:
        """使用模型进行预测"""
        # 模拟预测过程
        # 实际实现需要调用真实的模型预测接口

        import random

        prediction = MarketEnvJudgeOutputContract(
            environment=random.choice(list(MarketEnvironment)),
            trend_direction=random.choice(list(TrendDirection)),
            volatility_state=random.choice(list(VolatilityState)),
            confidence=random.uniform(0.3, 0.95),
            probability_distribution={env: 1 / len(MarketEnvironment) for env in MarketEnvironment},
            trend_strength=random.uniform(-1, 1),
            timestamp=data_row["timestamp"],
            model_version=model["version"],
            processing_time_ms=random.uniform(10, 100),
        )

        return prediction

    def _generate_backtest_result(
        self, model_version: str, config: BacktestConfig, accuracy_records: list[AccuracyRecord]
    ) -> BacktestResult:
        """生成回测结果报告"""
        if not accuracy_records:
            raise ValueError("准确性记录为空")

        # 计算基础性能指标
        total_predictions = len(accuracy_records)

        environment_correct = sum(
            1 for r in accuracy_records if r.predicted_environment == r.actual_environment
        )
        trend_correct = sum(1 for r in accuracy_records if r.predicted_trend == r.actual_trend)
        volatility_correct = sum(
            1 for r in accuracy_records if r.predicted_volatility == r.actual_volatility
        )
        overall_correct = sum(
            1
            for r in accuracy_records
            if (
                r.predicted_environment == r.actual_environment
                and r.predicted_trend == r.actual_trend
                and r.predicted_volatility == r.actual_volatility
            )
        )

        overall_accuracy = overall_correct / total_predictions
        environment_accuracy = environment_correct / total_predictions
        trend_accuracy = trend_correct / total_predictions
        volatility_accuracy = volatility_correct / total_predictions

        # 计算统计指标
        daily_accuracies = self._calculate_daily_accuracies(accuracy_records)
        accuracy_values = list(daily_accuracies.values())
        accuracy_std = np.std(accuracy_values) if len(accuracy_values) > 1 else 0.0

        # 置信区间
        if len(accuracy_values) > 1:
            confidence_interval = stats.t.interval(
                config.confidence_level,
                len(accuracy_values) - 1,
                loc=np.mean(accuracy_values),
                scale=stats.sem(accuracy_values),
            )
        else:
            confidence_interval = (overall_accuracy, overall_accuracy)

        # 时间序列分析
        weekly_accuracy = self._calculate_weekly_accuracies(accuracy_records)
        monthly_accuracy = self._calculate_monthly_accuracies(accuracy_records)

        # 分环境性能
        environment_performance = self._calculate_environment_performance(accuracy_records)

        # 置信度分析
        confidence_vs_accuracy = self._calculate_confidence_vs_accuracy(accuracy_records)

        # 混淆矩阵
        confusion_matrix = self._calculate_confusion_matrix(accuracy_records)

        # 常见错误
        common_errors = self._analyze_common_errors(accuracy_records)

        # 性能趋势
        performance_trend = self._calculate_performance_trend(accuracy_records)

        # 统计检验
        statistical_tests = self._run_statistical_tests(accuracy_records, config)

        return BacktestResult(
            model_version=model_version,
            config=config,
            total_predictions=total_predictions,
            overall_accuracy=overall_accuracy,
            environment_accuracy=environment_accuracy,
            trend_accuracy=trend_accuracy,
            volatility_accuracy=volatility_accuracy,
            accuracy_std=float(accuracy_std),
            accuracy_confidence_interval=confidence_interval,
            daily_accuracy=daily_accuracies,
            weekly_accuracy=weekly_accuracy,
            monthly_accuracy=monthly_accuracy,
            environment_performance=environment_performance,
            confidence_vs_accuracy=confidence_vs_accuracy,
            confusion_matrix=confusion_matrix,
            common_errors=common_errors,
            performance_trend=performance_trend,
            statistical_tests=statistical_tests,
        )

    def _calculate_daily_accuracies(self, records: list[AccuracyRecord]) -> dict[str, float]:
        """计算每日准确率"""
        daily_data: dict[str, list[float]] = {}
        for record in records:
            date_key = record.timestamp.date().isoformat()
            if date_key not in daily_data:
                daily_data[date_key] = []

            correct = (
                record.predicted_environment == record.actual_environment
                and record.predicted_trend == record.actual_trend
                and record.predicted_volatility == record.actual_volatility
            )
            daily_data[date_key].append(1.0 if correct else 0.0)

        return {date: float(np.mean(accuracies)) for date, accuracies in daily_data.items()}

    def _calculate_weekly_accuracies(self, records: list[AccuracyRecord]) -> dict[str, float]:
        """计算每周准确率"""
        weekly_data: dict[str, list[float]] = {}
        for record in records:
            # 获取周的开始日期
            week_start = record.timestamp.date() - timedelta(days=record.timestamp.weekday())
            week_key = week_start.isoformat()

            if week_key not in weekly_data:
                weekly_data[week_key] = []

            correct = (
                record.predicted_environment == record.actual_environment
                and record.predicted_trend == record.actual_trend
                and record.predicted_volatility == record.actual_volatility
            )
            weekly_data[week_key].append(1.0 if correct else 0.0)

        return {week: float(np.mean(accuracies)) for week, accuracies in weekly_data.items()}

    def _calculate_monthly_accuracies(self, records: list[AccuracyRecord]) -> dict[str, float]:
        """计算每月准确率"""
        monthly_data: dict[str, list[float]] = {}
        for record in records:
            month_key = record.timestamp.strftime("%Y-%m")
            if month_key not in monthly_data:
                monthly_data[month_key] = []

            correct = (
                record.predicted_environment == record.actual_environment
                and record.predicted_trend == record.actual_trend
                and record.predicted_volatility == record.actual_volatility
            )
            monthly_data[month_key].append(1.0 if correct else 0.0)

        return {month: float(np.mean(accuracies)) for month, accuracies in monthly_data.items()}

    def _calculate_environment_performance(
        self, records: list[AccuracyRecord]
    ) -> dict[str, dict[str, float]]:
        """计算分环境性能"""
        env_data: dict[str, dict[str, float]] = {}
        for env in MarketEnvironment:
            env_records = [r for r in records if r.actual_environment == env]
            if env_records:
                env_correct = sum(
                    1 for r in env_records if r.predicted_environment == r.actual_environment
                )
                env_data[env.value] = {
                    "accuracy": env_correct / len(env_records),
                    "count": float(len(env_records)),
                    "avg_confidence": float(np.mean([r.confidence for r in env_records])),
                }
        return env_data

    def _calculate_confidence_vs_accuracy(
        self, records: list[AccuracyRecord]
    ) -> dict[str, dict[str, float]]:
        """计算置信度与准确率的关系"""
        confidence_buckets = {
            "very_low": (0.0, 0.4),
            "low": (0.4, 0.6),
            "medium": (0.6, 0.8),
            "high": (0.8, 0.9),
            "very_high": (0.9, 1.0),
        }

        result: dict[str, dict[str, float]] = {}
        for bucket_name, (min_conf, max_conf) in confidence_buckets.items():
            bucket_records = [r for r in records if min_conf <= r.confidence < max_conf]

            if bucket_records:
                correct = sum(
                    1
                    for r in bucket_records
                    if (
                        r.predicted_environment == r.actual_environment
                        and r.predicted_trend == r.actual_trend
                        and r.predicted_volatility == r.actual_volatility
                    )
                )

                result[bucket_name] = {
                    "accuracy": correct / len(bucket_records),
                    "count": float(len(bucket_records)),
                    "avg_confidence": float(np.mean([r.confidence for r in bucket_records])),
                }

        return result

    def _calculate_confusion_matrix(
        self, records: list[AccuracyRecord]
    ) -> dict[str, dict[str, int]]:
        """计算混淆矩阵"""
        env_matrix: dict[str, dict[str, int]] = {}
        for actual_env in MarketEnvironment:
            env_matrix[actual_env.value] = {}
            for predicted_env in MarketEnvironment:
                count = sum(
                    1
                    for r in records
                    if (
                        r.actual_environment == actual_env
                        and r.predicted_environment == predicted_env
                    )
                )
                env_matrix[actual_env.value][predicted_env.value] = count
        return env_matrix

    def _analyze_common_errors(self, records: list[AccuracyRecord]) -> list[dict[str, Any]]:
        """分析常见错误"""
        error_patterns: dict[tuple[str, str, str], _ErrorPatternStats] = {}

        for record in records:
            if (
                record.predicted_environment != record.actual_environment
                or record.predicted_trend != record.actual_trend
                or record.predicted_volatility != record.actual_volatility
            ):
                error_key = (
                    f"{record.actual_environment.value}->{record.predicted_environment.value}",
                    f"{record.actual_trend.value}->{record.predicted_trend.value}",
                    f"{record.actual_volatility.value}->{record.predicted_volatility.value}",
                )

                if error_key not in error_patterns:
                    error_patterns[error_key] = {
                        "count": 0,
                        "avg_confidence": 0.0,
                        "confidences": [],
                    }

                error_patterns[error_key]["count"] += 1
                error_patterns[error_key]["confidences"].append(float(record.confidence))

        # 计算平均置信度并排序
        common_errors: list[_CommonErrorEntry] = []
        for error_key, data in error_patterns.items():
            data["avg_confidence"] = float(np.mean(data["confidences"]))
            common_errors.append(
                {
                    "error_pattern": error_key,
                    "count": data["count"],
                    "avg_confidence": data["avg_confidence"],
                    "frequency": data["count"] / len(records),
                }
            )

        # 按频率排序，返回前10个
        common_errors.sort(key=lambda x: x["count"], reverse=True)
        return [dict(item) for item in common_errors[:10]]

    def _calculate_performance_trend(self, records: list[AccuracyRecord]) -> list[dict[str, Any]]:
        """计算性能趋势"""
        # 按小时分组
        hourly_data: dict[datetime, list[_HourlyRecord]] = {}
        for record in records:
            hour_key = record.timestamp.replace(minute=0, second=0, microsecond=0)
            if hour_key not in hourly_data:
                hourly_data[hour_key] = []

            correct = (
                record.predicted_environment == record.actual_environment
                and record.predicted_trend == record.actual_trend
                and record.predicted_volatility == record.actual_volatility
            )
            hourly_data[hour_key].append(
                {"correct": correct, "confidence": float(record.confidence)}
            )

        trend_data: list[dict[str, Any]] = []
        for hour, hour_records in sorted(hourly_data.items()):
            accuracy = float(np.mean([1.0 if r["correct"] else 0.0 for r in hour_records]))
            avg_confidence = float(np.mean([r["confidence"] for r in hour_records]))

            trend_data.append(
                {
                    "timestamp": hour.isoformat(),
                    "accuracy": accuracy,
                    "avg_confidence": avg_confidence,
                    "count": len(hour_records),
                }
            )

        return trend_data

    def _run_statistical_tests(
        self, records: list[AccuracyRecord], config: BacktestConfig
    ) -> dict[str, Any]:
        """运行统计检验"""
        tests = {}

        # 准确率的正态性检验
        daily_accuracies = list(self._calculate_daily_accuracies(records).values())
        if len(daily_accuracies) > 3:
            shapiro_stat, shapiro_p = stats.shapiro(daily_accuracies)
            tests["normality_test"] = {
                "statistic": shapiro_stat,
                "p_value": shapiro_p,
                "is_normal": shapiro_p > 0.05,
            }

        # 置信度与准确率的相关性
        confidences = [r.confidence for r in records]
        accuracies = [
            1.0
            if (
                r.predicted_environment == r.actual_environment
                and r.predicted_trend == r.actual_trend
                and r.predicted_volatility == r.actual_volatility
            )
            else 0.0
            for r in records
        ]

        if len(confidences) > 1:
            correlation, correlation_p = stats.pearsonr(confidences, accuracies)
            tests["confidence_accuracy_correlation"] = {
                "correlation": correlation,
                "p_value": correlation_p,
                "is_significant": correlation_p < 0.05,
            }

        return tests

    def _calculate_effect_size(self, baseline: list[float], comparison: list[float]) -> float:
        """计算效应量(Cohen's d)"""
        if not baseline or not comparison:
            return 0.0

        pooled_std = np.sqrt(
            (
                (len(baseline) - 1) * np.var(baseline, ddof=1)
                + (len(comparison) - 1) * np.var(comparison, ddof=1)
            )
            / (len(baseline) + len(comparison) - 2)
        )

        if pooled_std == 0:
            return 0.0

        return (np.mean(comparison) - np.mean(baseline)) / pooled_std

    def _generate_recommendation(
        self, accuracy_improvement: float, statistical_significance: bool, effect_size: float
    ) -> str:
        """生成推荐结论"""
        if accuracy_improvement > 0.05 and statistical_significance and abs(effect_size) > 0.5:
            return "强烈推荐升级：性能显著提升且统计显著"
        elif accuracy_improvement > 0.02 and statistical_significance:
            return "推荐升级：性能有提升且统计显著"
        elif accuracy_improvement > 0.01:
            return "谨慎升级：性能略有提升但统计显著性不足"
        elif abs(accuracy_improvement) < 0.01:
            return "保持现状：性能差异不明显"
        else:
            return "不推荐升级：性能可能下降"
