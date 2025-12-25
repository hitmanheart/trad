"""模型比较器模块

提供多模型比较、排名和评估功能
"""

import logging
from collections.abc import Callable
from typing import Any


class ModelComparator:
    """模型比较器

    提供多模型比较、排名和评估功能
    """

    def __init__(self):
        """初始化模型比较器"""
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.logger.info("ModelComparator 初始化完成")

    def compare_models(
        self,
        models: list[tuple[str, Any]] | list[Any],
        test_data: Any,
        config: Any,
        evaluator_func: Callable[[Any, Any, Any], Any],
    ) -> dict[str, Any]:
        """比较多个模型性能

        Args:
            models: 模型列表,可以是(name, model)元组列表或模型列表
            test_data: 测试数据
            config: 评估配置
            evaluator_func: 评估函数

        Returns:
            Dict[str, EvaluationResult]: 模型名称到评估结果的映射

        """
        self.logger.info(f"开始比较 {len(models)} 个模型")
        results = {}
        for i, model_item in enumerate(models):
            try:
                # 处理不同格式的模型输入
                if isinstance(model_item, tuple) and len(model_item) == 2:
                    model_name, model = model_item
                else:
                    model_name = f"model_{i}"
                    model = model_item
                self.logger.info(f"评估模型: {model_name}")
                # 使用提供的评估函数评估模型
                result = evaluator_func(model, test_data, config)
                results[model_name] = result
                self.logger.info(
                    f"模型 {model_name} 评估完成,成功: {getattr(result, 'success', 'unknown')}",
                )
            except Exception as e:
                # 确保始终有一个有效的model_key
                model_key = f"model_{i}"
                # 安全地尝试获取model_name
                try:
                    # 只有当model_name已定义时才使用它
                    if "model_name" in locals():
                        model_key = locals()["model_name"]
                except Exception:
                    # 如果出错，使用默认值
                    pass
                self.logger.error(
                    f"评估模型 {model_key} 失败: {e}",
                )
                # 创建失败结果
                results[model_key] = {
                    "success": False,
                    "error_message": str(e),
                }
        success_count = len([r for r in results.values() if getattr(r, "success", False)])
        self.logger.info(
            f"模型比较完成,成功评估 {success_count} 个模型",
        )
        return results

    def get_evaluation_summary(
        self,
        evaluation_results: dict[str, Any],
    ) -> Any:
        """生成评估结果摘要

        Args:
            evaluation_results: 评估结果字典

        Returns:
            pd.DataFrame: 包含关键指标的摘要表格

        """
        self.logger.info(f"生成 {len(evaluation_results)} 个模型的评估摘要")
        summary_data = []
        # 安全导入pandas
        try:
            import pandas as pd

            for model_name, result in evaluation_results.items():
                if getattr(result, "success", False) and getattr(
                    result, "performance_metrics", None
                ):
                    metrics = result.performance_metrics
                    summary_data.append(
                        {
                            "model_name": model_name,
                            "total_return": getattr(metrics, "total_return", 0.0) or 0.0,
                            "sharpe_ratio": getattr(metrics, "sharpe_ratio", 0.0) or 0.0,
                            "max_drawdown": getattr(metrics, "max_drawdown", 0.0) or 0.0,
                            "annualized_return": getattr(metrics, "annualized_return", 0.0) or 0.0,
                            "volatility": getattr(metrics, "volatility", 0.0) or 0.0,
                            "sortino_ratio": getattr(metrics, "sortino_ratio", 0.0) or 0.0,
                            "calmar_ratio": getattr(metrics, "calmar_ratio", 0.0) or 0.0,
                            "win_rate": getattr(metrics, "win_rate", 0.0) or 0.0,
                            "profit_factor": getattr(metrics, "profit_factor", 0.0) or 0.0,
                            "success": getattr(result, "success", False),
                        },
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
                        },
                    )
            summary_df = pd.DataFrame(summary_data)
            self.logger.info(f"评估摘要生成完成,包含 {len(summary_df)} 行数据")
            return summary_df
        except Exception as e:
            self.logger.error(f"生成评估摘要失败: {e}")
            # 如果pandas不可用，返回基础数据结构
            return summary_data

    def rank_models(self, evaluation_results: dict[str, Any]) -> Any:
        """对模型进行排名

        Args:
            evaluation_results: 评估结果字典

        Returns:
            pd.DataFrame: 按综合得分排序的模型排名

        """
        self.logger.info(f"对 {len(evaluation_results)} 个模型进行排名")
        ranking_data = []
        # 安全导入pandas
        try:
            import pandas as pd

            for model_name, result in evaluation_results.items():
                if getattr(result, "success", False) and getattr(
                    result, "performance_metrics", None
                ):
                    metrics = result.performance_metrics
                    # 计算综合得分(基于多个关键指标)
                    # 使用加权平均(重点关注夏普比率、收益率、最大回撤)
                    sharpe_score = (getattr(metrics, "sharpe_ratio", 0.0) or 0.0) * 0.4
                    return_score = (getattr(metrics, "total_return", 0.0) or 0.0) * 0.3
                    # 回撤越小越好
                    drawdown_score = -(getattr(metrics, "max_drawdown", 0.0) or 0.0) * 0.2
                    win_rate_score = (getattr(metrics, "win_rate", 0.0) or 0.0) * 0.1
                    composite_score = sharpe_score + return_score + drawdown_score + win_rate_score
                    ranking_data.append(
                        {
                            "model_name": model_name,
                            "composite_score": composite_score,
                            "sharpe_ratio": getattr(metrics, "sharpe_ratio", 0.0) or 0.0,
                            "total_return": getattr(metrics, "total_return", 0.0) or 0.0,
                            "max_drawdown": getattr(metrics, "max_drawdown", 0.0) or 0.0,
                            "win_rate": getattr(metrics, "win_rate", 0.0) or 0.0,
                        },
                    )
                else:
                    # 为失败的评估添加低分
                    ranking_data.append(
                        {
                            "model_name": model_name,
                            "composite_score": -999.0,  # 低分
                            "sharpe_ratio": 0.0,
                            "total_return": 0.0,
                            "max_drawdown": 0.0,
                            "win_rate": 0.0,
                        },
                    )
            # 按综合得分降序排序
            ranking_df = pd.DataFrame(ranking_data)
            ranking_df = ranking_df.sort_values("composite_score", ascending=False).reset_index(
                drop=True,
            )
            best_model = ranking_df.iloc[0]["model_name"] if not ranking_df.empty else "None"
            self.logger.info(
                f"模型排名完成,最佳模型: {best_model}",
            )
            return ranking_df
        except Exception as e:
            self.logger.error(f"模型排名失败: {e}")
            # 如果pandas不可用，返回基础数据结构
            return ranking_data

    def get_detailed_comparison(
        self,
        evaluation_results: dict[str, Any],
    ) -> Any:
        """获取详细的模型比较结果

        Args:
            evaluation_results: 评估结果字典

        Returns:
            pd.DataFrame: 包含所有指标的详细比较表格

        """
        self.logger.info(f"生成 {len(evaluation_results)} 个模型的详细比较")
        detailed_data = []
        # 安全导入pandas
        try:
            import pandas as pd

            for model_name, result in evaluation_results.items():
                if getattr(result, "success", False) and getattr(
                    result, "performance_metrics", None
                ):
                    metrics = result.performance_metrics
                    detailed_data.append(
                        {
                            "model_name": model_name,
                            "success": getattr(result, "success", False),
                            "total_return": getattr(metrics, "total_return", 0.0) or 0.0,
                            "sharpe_ratio": getattr(metrics, "sharpe_ratio", 0.0) or 0.0,
                            "max_drawdown": getattr(metrics, "max_drawdown", 0.0) or 0.0,
                            "annualized_return": getattr(metrics, "annualized_return", 0.0) or 0.0,
                            "volatility": getattr(metrics, "volatility", 0.0) or 0.0,
                            "sortino_ratio": getattr(metrics, "sortino_ratio", 0.0) or 0.0,
                            "calmar_ratio": getattr(metrics, "calmar_ratio", 0.0) or 0.0,
                            "win_rate": getattr(metrics, "win_rate", 0.0) or 0.0,
                            "profit_factor": getattr(metrics, "profit_factor", 0.0) or 0.0,
                            "total_trades": getattr(metrics, "total_trades", 0) or 0,
                            "avg_trade_return": getattr(metrics, "avg_trade_return", 0.0) or 0.0,
                            "best_trade": getattr(metrics, "best_trade", 0.0) or 0.0,
                            "worst_trade": getattr(metrics, "worst_trade", 0.0) or 0.0,
                            "longest_drawdown": getattr(metrics, "longest_drawdown", 0) or 0,
                            "recovery_factor": getattr(metrics, "recovery_factor", 0.0) or 0.0,
                            "expectancy": getattr(metrics, "expectancy", 0.0) or 0.0,
                            "kelly_criterion": getattr(metrics, "kelly_criterion", 0.0) or 0.0,
                        },
                    )
                else:
                    # 为失败的评估添加默认值
                    detailed_data.append(
                        {
                            "model_name": model_name,
                            "success": False,
                            "total_return": 0.0,
                            "sharpe_ratio": 0.0,
                            "max_drawdown": 0.0,
                            "annualized_return": 0.0,
                            "volatility": 0.0,
                            "sortino_ratio": 0.0,
                            "calmar_ratio": 0.0,
                            "win_rate": 0.0,
                            "profit_factor": 0.0,
                            "total_trades": 0,
                            "avg_trade_return": 0.0,
                            "best_trade": 0.0,
                            "worst_trade": 0.0,
                            "longest_drawdown": 0,
                            "recovery_factor": 0.0,
                            "expectancy": 0.0,
                            "kelly_criterion": 0.0,
                        },
                    )
            detailed_df = pd.DataFrame(detailed_data)
            self.logger.info(f"详细比较生成完成,包含 {len(detailed_df)} 行数据")
            return detailed_df
        except Exception as e:
            self.logger.error(f"生成详细比较失败: {e}")
            # 如果pandas不可用，返回基础数据结构
            return detailed_data

    def save_comparison_results(
        self,
        evaluation_results: dict[str, Any],
        output_path: str,
    ) -> None:
        """保存比较结果到文件

        Args:
            evaluation_results: 评估结果字典
            output_path: 输出文件路径

        """
        self.logger.info(f"保存比较结果到: {output_path}")
        # 生成所有类型的比较结果
        summary_df = self.get_evaluation_summary(evaluation_results)
        ranking_df = self.rank_models(evaluation_results)
        detailed_df = self.get_detailed_comparison(evaluation_results)

        # 安全导入pandas和openpyxl
        try:
            import pandas as pd

            # 使用Excel格式保存多个工作表
            with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
                if hasattr(summary_df, "to_excel"):
                    summary_df.to_excel(writer, sheet_name="摘要", index=False)
                if hasattr(ranking_df, "to_excel"):
                    ranking_df.to_excel(writer, sheet_name="排名", index=False)
                if hasattr(detailed_df, "to_excel"):
                    detailed_df.to_excel(writer, sheet_name="详细比较", index=False)
            self.logger.info(f"比较结果已保存到: {output_path}")
        except Exception as e:
            self.logger.error(f"保存比较结果失败: {e}")
            # 如果pandas不可用，尝试保存为CSV格式
            try:
                import csv

                csv_path = output_path.replace(".xlsx", "_summary.csv")
                with open(csv_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    if isinstance(summary_df, list) and summary_df:
                        writer.writerow(summary_df[0].keys())
                        for row in summary_df:
                            writer.writerow(row.values())
                self.logger.info(f"摘要结果已保存为CSV格式: {csv_path}")
            except Exception as csv_error:
                self.logger.error(f"保存CSV格式结果也失败: {csv_error}")
