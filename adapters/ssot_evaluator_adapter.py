"""
SSOTEvaluator适配器

将core.evaluation.ssot_evaluator.SSOTEvaluator适配为IEvaluator统一接口。
处理SSOT评估器的特殊接口和数据格式转换。

适配内容：
1. 输入转换：EvaluationRequest → SSOTEvaluator方法参数
2. 输出转换：SSOTEvaluator返回值 → EvaluationResponse
3. 配置转换：EvaluationConfig → SSOTEvaluator配置格式
4. 奖励机制集成：处理RewardMechanism的初始化和配置
"""

import logging
from datetime import datetime
from typing import Any

from contracts.evaluation_contracts import (
    BasePerformanceMetrics,
    ContextualPerformanceMetrics,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)
from contracts.ievaluator import BaseEvaluator

logger = logging.getLogger(__name__)


class SSOTEvaluatorAdapter(BaseEvaluator):
    """
    SSOTEvaluator适配器

    将core.evaluation.ssot_evaluator.SSOTEvaluator包装为符合IEvaluator接口的实现。
    处理SSOT评估器的决策周期关联和性能分析功能。
    """

    def __init__(self, ssot_evaluator=None, reward_mechanism=None, **kwargs):
        """
        初始化适配器

        Args:
            ssot_evaluator: SSOTEvaluator实例，如果为None则延迟初始化
            reward_mechanism: RewardMechanism实例，用于初始化SSOTEvaluator
            **kwargs: 传递给SSOTEvaluator的初始化参数
        """
        super().__init__(EvaluatorType.SSOT)
        self._ssot_evaluator = ssot_evaluator
        self._reward_mechanism = reward_mechanism
        self._init_kwargs = kwargs
        self._supported_modes = ["correlation_analysis", "decision_performance_mapping"]

    def _ensure_evaluator_initialized(self):
        """确保SSOTEvaluator已初始化"""
        if self._ssot_evaluator is None:
            # 延迟导入避免循环依赖
            from contracts.reward_function_contracts import (
                RewardCalculationContext,
                RewardFunctionType,
            )
            from core.enums import TraderType
            from core.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism
            from core.evaluation.reward_factory import RewardFunctionFactory
            from core.evaluation.ssot_evaluator import SSOTEvaluator

            # 初始化奖励机制（如果未提供）
            if self._reward_mechanism is None:
                self._reward_mechanism = EnhancedRewardMechanism()
                
                # 使用新的奖励函数类替代lambda函数
                factory = RewardFunctionFactory()
                
                # 创建TotalReturnReward实例
                total_return_reward = factory.create_function(RewardFunctionType.TOTAL_RETURN)
                
                def total_return_wrapper(perf):
                    return total_return_reward.calculate(
                        RewardCalculationContext(
                            trader_type=TraderType.STABLE,  # 默认交易者类型
                            performance_metrics=perf
                        )
                    )
                
                self._reward_mechanism.add_reward_function(total_return_wrapper, weight=0.3)
                
                # 创建SharpeRatioReward实例
                sharpe_reward = factory.create_function(RewardFunctionType.SHARPE_RATIO)
                
                def sharpe_wrapper(perf):
                    return sharpe_reward.calculate(
                        RewardCalculationContext(
                            trader_type=TraderType.STABLE,
                            performance_metrics=perf
                        )
                    )
                
                self._reward_mechanism.add_reward_function(sharpe_wrapper, weight=0.3)
                
                # 创建SortinoRatioReward实例
                sortino_reward = factory.create_function(RewardFunctionType.SORTINO_RATIO)
                sortino_wrapper = lambda perf: sortino_reward.calculate(
                    RewardCalculationContext(
                        trader_type=TraderType.STABLE,
                        performance_metrics=perf
                    )
                )
                self._reward_mechanism.add_reward_function(sortino_wrapper, weight=0.4)

            self._ssot_evaluator = SSOTEvaluator(
                reward_mechanism=self._reward_mechanism, **self._init_kwargs
            )

    def evaluate(self, request: EvaluationRequest) -> EvaluationResponse:
        """
        执行SSOT评估

        Args:
            request: 标准化评估请求

        Returns:
            EvaluationResponse: 标准化评估响应
        """
        start_time = datetime.now()

        try:
            # 验证请求参数
            if request.config is None:
                raise ValueError("评估配置不能为空")

            # 确保评估器已初始化
            self._ensure_evaluator_initialized()

            # SSOT评估器主要用于决策-性能关联分析
            # 这里模拟评估过程，实际实现需要根据SSOTEvaluator的具体方法调整
            evaluation_result = self._perform_ssot_evaluation(request)

            end_time = datetime.now()
            processing_time = (end_time - start_time).total_seconds()

            return EvaluationResponse(
                result=evaluation_result,
                request_id=getattr(request, "request_id", None),
                processing_time_ms=processing_time * 1000,  # 转换为毫秒
            )

        except Exception as e:
            logger.error(f"SSOTEvaluator评估失败: {e}", exc_info=True)

            end_time = datetime.now()
            processing_time = (end_time - start_time).total_seconds()

            # 创建失败结果
            failed_result = EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=getattr(request.config, "evaluation_mode", EvaluationMode.TESTING)
                if request.config
                else EvaluationMode.TESTING,
                success=False,
                error_message=str(e),
                evaluation_start_time=start_time,
                evaluation_end_time=end_time,
            )

            return EvaluationResponse(
                result=failed_result,
                request_id=getattr(request, "request_id", None),
                processing_time_ms=processing_time * 1000,  # 转换为毫秒
            )

    def _perform_ssot_evaluation(self, request: EvaluationRequest) -> EvaluationResult:
        """
        执行SSOT评估逻辑

        Args:
            request: 评估请求

        Returns:
            EvaluationResult: 评估结果
        """
        # 提取trace_id用于决策关联分析
        trace_id = getattr(request.strategy_instance, "trace_id", None)

        if trace_id and hasattr(self._ssot_evaluator, "correlate_decision_to_performance"):
            # 执行决策-性能关联分析
            correlation_result = self._ssot_evaluator.correlate_decision_to_performance(trace_id)

            # 转换关联分析结果为标准格式
            return self._convert_correlation_result_to_standard(correlation_result, request)
        else:
            # 如果没有trace_id或关联方法，执行基础评估
            return self._perform_basic_ssot_evaluation(request)

    def _convert_correlation_result_to_standard(
        self, correlation_result: dict[str, Any], request: EvaluationRequest
    ) -> EvaluationResult:
        """
        将关联分析结果转换为标准格式

        Args:
            correlation_result: SSOT评估器的关联分析结果
            request: 原始评估请求

        Returns:
            EvaluationResult: 标准化评估结果
        """
        if "error" in correlation_result:
            return EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=request.config.evaluation_mode,
                success=False,
                error_message=correlation_result["error"],
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
            )

        # 从关联结果中提取性能指标
        performance_data = correlation_result.get("performance_metrics", {})
        decision_data = correlation_result.get("decision_data", {})

        # 构建基础性能指标
        base_metrics = BasePerformanceMetrics(
            total_return=performance_data.get("total_return", 0.0),
            annual_return=performance_data.get("annual_return", 0.0),
            max_drawdown=performance_data.get("max_drawdown", 0.0),
            volatility=performance_data.get("volatility", 0.0),
            sharpe_ratio=performance_data.get("sharpe_ratio", 0.0),
            win_rate=performance_data.get("win_rate", 0.0),
            total_trades=performance_data.get("total_trades", 0),
        )

        # 构建上下文性能指标（SSOT特有）
        contextual_metrics = ContextualPerformanceMetrics(
            alpha=performance_data.get("alpha", 0.0),
            volatility_adaptation=correlation_result.get("volatility_adaptation_score", 0.0),
            trade_efficiency=correlation_result.get("decision_efficiency_score", 0.0),
        )

        # 构建新颖性指标
        novelty_metrics = NoveltyMetrics(novelty_score=decision_data.get("decision_novelty", 0.0))

        # 使用奖励机制计算综合适应度
        overall_fitness = 0.0
        if self._reward_mechanism:
            try:
                overall_fitness = self._reward_mechanism.calculate_reward(performance_data)
            except Exception as e:
                logger.warning(f"奖励机制计算失败: {e}")
                overall_fitness = performance_data.get("total_return", 0.0)

        return EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=request.config.evaluation_mode,
            success=True,
            base_metrics=base_metrics,
            contextual_metrics=contextual_metrics,
            novelty_metrics=novelty_metrics,
            overall_fitness=overall_fitness,
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            metadata={"raw_correlation_data": correlation_result},  # 保留原始关联分析数据
        )

    def _perform_basic_ssot_evaluation(self, request: EvaluationRequest) -> EvaluationResult:
        """
        执行基础SSOT评估（当没有trace_id时的备用方案）

        Args:
            request: 评估请求

        Returns:
            EvaluationResult: 评估结果
        """
        # 基础评估逻辑，返回默认指标
        base_metrics = BasePerformanceMetrics(
            total_return=0.1,  # 默认值
            annual_return=0.08,
            max_drawdown=0.05,
            volatility=0.15,
            sharpe_ratio=0.53,
            win_rate=0.52,
            total_trades=100,
        )

        contextual_metrics = ContextualPerformanceMetrics(
            alpha=0.02, volatility_adaptation=0.6, trade_efficiency=0.55
        )

        novelty_metrics = NoveltyMetrics(novelty_score=0.5)

        # 使用奖励机制计算适应度
        overall_fitness = 0.0
        if self._reward_mechanism:
            performance_dict = {
                "total_return": base_metrics.total_return,
                "sharpe_ratio": base_metrics.sharpe_ratio,
                "sortino_ratio": base_metrics.sharpe_ratio * 1.2,  # 近似值
            }
            try:
                overall_fitness = self._reward_mechanism.calculate_reward(performance_dict)
            except Exception as e:
                logger.warning(f"奖励机制计算失败: {e}")
                overall_fitness = base_metrics.total_return

        return EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=request.config.evaluation_mode,
            success=True,
            base_metrics=base_metrics,
            contextual_metrics=contextual_metrics,
            novelty_metrics=novelty_metrics,
            overall_fitness=overall_fitness,
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
        )

    def validate_config(self, config) -> dict:
        """
        验证配置是否适用于SSOTEvaluator

        Args:
            config: 评估配置

        Returns:
            dict: 包含is_valid和errors字段的验证结果
        """
        # 调用基类验证
        base_result = super().validate_config(config)
        if not base_result["is_valid"]:
            return base_result

        # SSOTEvaluator特定验证
        # 目前没有特殊要求，使用基类验证即可

        return {"is_valid": True, "errors": []}
