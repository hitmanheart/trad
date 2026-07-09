"""模型比较器
提供多模型比较、排名和评估摘要功能
"""

import logging
from collections.abc import Callable

import pandas as pd

from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationResult
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from zcore.evaluation import compute_trading_fitness

logger = logging.getLogger(__name__)
JsonDict = dict[str, object]
RECOVERABLE_MODEL_COMPARATOR_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class ModelComparator:
    """模型比较器
    提供多模型比较、排名和评估摘要功能
    """

    def __init__(self) -> None:
        """初始化模型比较器"""
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.logger.info("ModelComparator初始化完成")

    def compare_models(
        self,
        models: list[tuple[str, object]] | list[object],
        test_data: object,
        config: EvaluationConfig,
        evaluator_func: Callable[[object, object, EvaluationConfig], EvaluationResult],
    ) -> dict[str, EvaluationResult]:
        """比较多个模型的性能

        Args:
            models: 模型列表，可以是(name, model)元组列表或模型列表
            test_data: 测试数据
            config: 评估配置
            evaluator_func: 评估函数

        Returns:
            Dict[str, EvaluationResult]: 模型名称到评估结果的映射

        """
        self.logger.info("开始比较%s个模型", len(models))

        results = {}

        for i, model_item in enumerate(models):
            try:
                # 处理不同的模型输入格式
                if isinstance(model_item, tuple) and len(model_item) == 2:
                    model_name, model = model_item
                else:
                    model_name = f"model_{i}"
                    model = model_item

                self.logger.info("评估模型: %s", model_name)

                # 使用提供的评估函数评估模型
                result = evaluator_func(model, test_data, config)
                results[model_name] = result

                self.logger.info("模型 %s 评估完成，成功: %s", model_name, result.success)

            except RECOVERABLE_MODEL_COMPARATOR_EXCEPTIONS as e:
                try:
                    model_name_str = model_name
                except NameError:
                    model_name_str = f"model_{i}"
                self.logger.error("评估模型 %s 失败: %s", model_name_str, e)
                # 创建失败结果
                try:
                    model_key = model_name
                except NameError:
                    model_key = f"model_{i}"
                results[model_key] = EvaluationResult(
                    evaluator_type=config.evaluator_type,
                    evaluation_mode=config.evaluation_mode,
                    success=False,
                    error_message=str(e),
                    performance_metrics=PerformanceMetrics(),
                    portfolio_history=[],
                    trade_history=[],
                )

        self.logger.info(
            "模型比较完成，成功评估%s个模型",
            len([r for r in results.values() if r.success]),
        )
        return results

    def get_evaluation_summary(
        self,
        evaluation_results: dict[str, EvaluationResult],
    ) -> pd.DataFrame:
        """生成评估结果摘要

        Args:
            evaluation_results: 评估结果字典

        Returns:
            pd.DataFrame: 包含关键指标的摘要表格

        """
        self.logger.info("生成%s个模型的评估摘要", len(evaluation_results))

        summary_data: list[JsonDict] = []

        for model_name, result in evaluation_results.items():
            if result.success and result.performance_metrics:
                metrics = result.performance_metrics
                summary_data.append(
                    {
                        "model_name": model_name,
                        "total_return": metrics.total_return or 0.0,
                        "sharpe_ratio": metrics.sharpe_ratio or 0.0,
                        "max_drawdown": metrics.max_drawdown or 0.0,
                        "annualized_return": metrics.annualized_return or 0.0,
                        "volatility": metrics.volatility or 0.0,
                        "sortino_ratio": metrics.sortino_ratio or 0.0,
                        "calmar_ratio": metrics.calmar_ratio or 0.0,
                        "win_rate": metrics.win_rate or 0.0,
                        "profit_factor": metrics.profit_factor or 0.0,
                        "success": result.success,
                    }
                )
            else:
                # 为失败的评估添加默认值
                summary_data.append(
                    {
                        "model_name": model_name,
                        "total_return": 0.0,
                        "sharpe_ratio": 0.0,
                        "max_drawdown": 0.0,
                        "annualized_return": 0.0,
                        "volatility": 0.0,
                        "sortino_ratio": 0.0,
                        "calmar_ratio": 0.0,
                        "win_rate": 0.0,
                        "profit_factor": 0.0,
                        "success": False,
                    }
                )

        summary_df = pd.DataFrame(summary_data)
        self.logger.info("评估摘要生成完成，包含%s行数据", len(summary_df))
        return summary_df

    def rank_models(self, evaluation_results: dict[str, EvaluationResult]) -> pd.DataFrame:
        """对模型进行排名

        Args:
            evaluation_results: 评估结果字典

        Returns:
            pd.DataFrame: 按 FitnessPolicy 的 fitness_score 排序（ok 优先）的模型排名。
            composite_score 仅作为 diagnostics 对照窗口保留，不作为最终排序依据。

        """
        self.logger.info("对%s个模型进行排名", len(evaluation_results))

        ranking_data: list[JsonDict] = []

        for model_name, result in evaluation_results.items():
            if result.success and result.performance_metrics:
                metrics = result.performance_metrics
                fitness = compute_trading_fitness(metrics)

                # 计算综合得分（基于多个关键指标）
                # 使用加权平均，重点关注夏普比率、收益率和最大回撤
                sharpe_score = (metrics.sharpe_ratio or 0.0) * 0.4
                return_score = (metrics.total_return or 0.0) * 0.3
                drawdown_score = -(metrics.max_drawdown or 0.0) * 0.2  # 回撤越小越好
                win_rate_score = (metrics.win_rate or 0.0) * 0.1

                composite_score = (
                    sharpe_score + return_score + drawdown_score + win_rate_score
                )

                ranking_data.append(
                    {
                        "model_name": model_name,
                        "composite_score": composite_score,
                        # B-line (monitoring-only): unified fitness diagnostics
                        "fitness_score": float(fitness.score),
                        "fitness_status": str(fitness.status),
                        "fitness_policy_version": str(fitness.policy_version_id),
                        "sharpe_ratio": metrics.sharpe_ratio or 0.0,
                        "total_return": metrics.total_return or 0.0,
                        "max_drawdown": metrics.max_drawdown or 0.0,
                        "win_rate": metrics.win_rate or 0.0,
                    }
                )
            else:
                # 为失败的评估添加最低分
                ranking_data.append(
                    {
                        "model_name": model_name,
                        "composite_score": -999.0,  # 最低分
                        "fitness_score": 0.0,
                        "fitness_status": "no_data",
                        "fitness_policy_version": "fitness_v1",
                        "sharpe_ratio": 0.0,
                        "total_return": 0.0,
                        "max_drawdown": 0.0,
                        "win_rate": 0.0,
                    }
                )

        # Phase-2: 以 FitnessPolicy 作为最终排序依据（ok 优先），并保留 legacy composite_score
        # 作为 diagnostics 对照窗口。
        ranking_df = pd.DataFrame(ranking_data)
        ranking_df["fitness_rank_score"] = ranking_df["fitness_score"].where(
            ranking_df["fitness_status"] == "ok",
            -1e9,
        )
        ranking_df = ranking_df.sort_values(
            ["fitness_rank_score", "composite_score"],
            ascending=[False, False],
        ).reset_index(drop=True)
        ranking_df = ranking_df.drop(columns=["fitness_rank_score"])

        self.logger.info(
            "模型排名完成，最佳模型: %s",
            ranking_df.iloc[0]["model_name"] if len(ranking_df) > 0 else "None",
        )
        return ranking_df

    def get_detailed_comparison(
        self,
        evaluation_results: dict[str, EvaluationResult],
    ) -> pd.DataFrame:
        """获取详细的模型比较结果

        Args:
            evaluation_results: 评估结果字典

        Returns:
            pd.DataFrame: 包含所有指标的详细比较表格

        """
        self.logger.info("生成%s个模型的详细比较", len(evaluation_results))

        detailed_data: list[JsonDict] = []

        for model_name, result in evaluation_results.items():
            if result.success and result.performance_metrics:
                metrics = result.performance_metrics
                detailed_data.append(
                    {
                        "model_name": model_name,
                        "success": result.success,
                        "evaluator_type": result.evaluator_type.value,
                        "evaluation_mode": result.evaluation_mode.value,
                        "total_return": metrics.total_return or 0.0,
                        "annualized_return": metrics.annualized_return or 0.0,
                        "sharpe_ratio": metrics.sharpe_ratio or 0.0,
                        "sortino_ratio": metrics.sortino_ratio or 0.0,
                        "calmar_ratio": metrics.calmar_ratio or 0.0,
                        "max_drawdown": metrics.max_drawdown or 0.0,
                        "volatility": metrics.volatility or 0.0,
                        "win_rate": metrics.win_rate or 0.0,
                        "profit_factor": metrics.profit_factor or 0.0,
                        "evaluation_duration": result.evaluation_duration_seconds or 0.0,
                        "error_message": result.error_message or "",
                    }
                )
            else:
                # 为失败的评估添加详细信息
                detailed_data.append(
                    {
                        "model_name": model_name,
                        "success": result.success,
                        "evaluator_type": (
                            result.evaluator_type.value if result.evaluator_type else "unknown"
                        ),
                        "evaluation_mode": (
                            result.evaluation_mode.value if result.evaluation_mode else "unknown"
                        ),
                        "total_return": 0.0,
                        "annualized_return": 0.0,
                        "sharpe_ratio": 0.0,
                        "sortino_ratio": 0.0,
                        "calmar_ratio": 0.0,
                        "max_drawdown": 0.0,
                        "volatility": 0.0,
                        "win_rate": 0.0,
                        "profit_factor": 0.0,
                        "evaluation_duration": result.evaluation_duration_seconds or 0.0,
                        "error_message": result.error_message or "Unknown error",
                    }
                )

        detailed_df = pd.DataFrame(detailed_data)
        self.logger.info("详细比较生成完成，包含%s行数据", len(detailed_df))
        return detailed_df

    def _evaluate_single_model(self, model: object, test_data: object) -> EvaluationResult:
        """评估单个模型（内部方法，用于测试mock）

        Args:
            model: 模型对象
            test_data: 测试数据

        Returns:
            EvaluationResult: 评估结果

        """
        # 这个方法主要用于测试中的mock，实际评估逻辑由外部evaluator_func提供
        self.logger.debug("_evaluate_single_model被调用（通常用于测试mock）")
        from share.contracts.evaluation_contracts import EvaluationMode, EvaluatorType

        return EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.BACKTEST,
            success=True,
            performance_metrics=PerformanceMetrics(),
        )
