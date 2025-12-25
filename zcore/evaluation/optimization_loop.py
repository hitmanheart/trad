# g:\gp\trad\core\evaluation\optimization_loop.py

from typing import Any

from share.di import get_global_registry
from share.interfaces import ILogger
from zcore.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster
from zcore.evaluation.feedback_analyzer import FeedbackAnalyzer

logger = get_global_registry().get_service(ILogger)


class OptimizationLoop:
    """编排反馈分析和参数调整, 形成一个完整的自优化循环."""

    def __init__(
        self,
        feedback_analyzer: FeedbackAnalyzer,
        parameter_adjuster: DynamicParameterAdjuster,
    ):
        """初始化优化循环.

        Args:
            feedback_analyzer (FeedbackAnalyzer): 用于分析历史表现的反馈分析器.
            parameter_adjuster (DynamicParameterAdjuster): 用于根据市场和反馈调整参数的调整器.

        """
        self.feedback_analyzer = feedback_analyzer
        self.parameter_adjuster = parameter_adjuster

    def run_cycle(
        self, trace_id: str | None = None, current_market_data: Any | None = None
    ) -> dict[str, Any]:
        """执行一个完整的优化周期.

        1. 从日志中分析反馈.
        2. 将分析结果传递给参数调整器.
        3. 基于更新后的内部状态, 生成新的参数建议.

        Args:
            trace_id (str, optional): 如果提供, 则只分析与此追踪ID相关的周期.
            current_market_data (Any, optional): 当前市场数据, 用于生成参数建议.
                如果未提供, 则跳过参数建议生成.

        Returns:
            dict[str, Any]: 包含优化周期结果的字典, 包括:
                - insights: 提取的反馈见解
                - suggested_parameters: 建议的策略参数 (如果提供了market_data)
                - feedback_applied: 是否成功应用了反馈

        """
        logger.info("开始执行优化周期 (Trace ID: %s). ", trace_id or "All")

        result: dict[str, Any] = {
            "insights": {},
            "suggested_parameters": None,
            "feedback_applied": False,
        }

        # 1. 分析反馈
        logs = self.feedback_analyzer.load_logs()
        rebalance_cycles = self.feedback_analyzer.get_rebalance_cycles(logs, trace_id)
        gating_decisions = self.feedback_analyzer.get_gating_decisions(logs, trace_id)

        # 2. 从反馈中提取见解 (Insights)
        insights = self._extract_insights_from_analysis(rebalance_cycles, gating_decisions)
        result["insights"] = insights

        # 3. 将见解融入参数调整器
        if insights:
            self.parameter_adjuster.incorporate_feedback(insights)
            result["feedback_applied"] = True
            logger.info("优化周期执行完毕. 参数调整器已更新反馈见解. ")
        else:
            logger.info("未从分析中提取到有效见解, 参数调整器未更新. ")

        # 4. 基于更新后的内部状态, 生成新的参数建议
        if current_market_data is not None:
            try:
                new_params = self.parameter_adjuster.suggest_parameters(current_market_data)
                result["suggested_parameters"] = new_params
                logger.info(f"生成新的参数建议: {new_params}")
            except Exception as e:
                logger.error(f"参数建议生成失败: {e}", exc_info=True)
                result["suggested_parameters"] = None
        else:
            logger.debug("未提供市场数据, 跳过参数建议生成. ")

        return result

    def _extract_insights_from_analysis(
        self,
        rebalance_cycles: dict,
        gating_decisions: dict,
    ) -> dict[str, Any]:
        """从分析结果中提取结构化的见解.
        （此为简化实现, 未来可扩展）
        """
        insights: dict[str, Any] = {
            "rebalance_feedback": {},
            "gating_feedback": {},
        }

        # 分析再平衡表现
        if rebalance_cycles:
            scaling_factors = [
                cycle["after_rebalance"]["scaling_factor"]
                for cycle in rebalance_cycles.values()
                if "after_rebalance" in cycle and "scaling_factor" in cycle["after_rebalance"]
            ]
            if scaling_factors:
                avg_scaling = sum(scaling_factors) / len(scaling_factors)
                insights["rebalance_feedback"]["avg_scaling_factor"] = avg_scaling

                if avg_scaling > 1.2:
                    insights["rebalance_feedback"]["trend"] = "over_reacting"
                elif avg_scaling < 0.8:
                    insights["rebalance_feedback"]["trend"] = "under_reacting"
                else:
                    insights["rebalance_feedback"]["trend"] = "balanced"

        # 分析门控决策
        if gating_decisions:
            all_decisions: list[dict[str, Any]] = []
            for decisions_list in gating_decisions.values():
                all_decisions.extend(decisions_list)

            analysis_result = self.feedback_analyzer.analyze_gating_performance(gating_decisions)
            if analysis_result:
                insights["gating_feedback"] = analysis_result

        logger.info(f"提取的反馈见解: {insights}")
        return insights
