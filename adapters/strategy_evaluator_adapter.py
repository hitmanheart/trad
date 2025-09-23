"""
StrategyEvaluator适配器

将autogen.evaluator.StrategyEvaluator适配为IEvaluator统一接口。
处理输入输出格式转换，保持原有评估逻辑不变。

适配内容：
1. 输入转换：EvaluationRequest → StrategyEvaluator.evaluate参数
2. 输出转换：StrategyEvaluator返回值 → EvaluationResponse
3. 配置转换：EvaluationConfig → StrategyEvaluator配置格式
4. 异常处理：统一异常格式和错误信息
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd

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


class StrategyEvaluatorAdapter(BaseEvaluator):
    """
    StrategyEvaluator适配器

    将autogen.evaluator.StrategyEvaluator包装为符合IEvaluator接口的实现。
    保持原有评估逻辑不变，仅进行接口适配。
    """

    def __init__(self, strategy_evaluator=None, **kwargs):
        """
        初始化适配器

        Args:
            strategy_evaluator: StrategyEvaluator实例，如果为None则延迟初始化
            **kwargs: 传递给StrategyEvaluator的初始化参数
        """
        super().__init__(EvaluatorType.AUTOGEN)
        self._strategy_evaluator = strategy_evaluator
        self._init_kwargs = kwargs
        self._supported_modes = ["single_strategy", "batch_evaluation"]

    def _ensure_evaluator_initialized(self, initial_capital: float = None):
        """确保StrategyEvaluator已初始化"""
        if self._strategy_evaluator is None:
            # 延迟导入避免循环依赖
            from autogen.evaluator import StrategyEvaluator

            init_kwargs = self._init_kwargs.copy()
            if initial_capital is not None:
                init_kwargs["initial_capital"] = initial_capital

            self._strategy_evaluator = StrategyEvaluator(**init_kwargs)

    def evaluate(self, request: EvaluationRequest) -> EvaluationResponse:
        """
        执行策略评估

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
            initial_capital = getattr(request.config, "initial_capital", 100000.0)
            self._ensure_evaluator_initialized(initial_capital)

            # 转换输入格式
            strategy_config, trader_type, market_data = self._convert_request_to_evaluator_params(
                request
            )

            # 调用原始评估器
            raw_result = self._strategy_evaluator.evaluate(
                strategy_config=strategy_config, trader_type=trader_type, data=market_data
            )

            # 转换输出格式
            evaluation_result = self._convert_evaluator_result_to_standard(raw_result, request)

            end_time = datetime.now()
            processing_time = (end_time - start_time).total_seconds()

            return EvaluationResponse(
                result=evaluation_result,
                processing_time_ms=processing_time * 1000,  # 转换为毫秒
            )

        except Exception as e:
            logger.error(f"StrategyEvaluator评估失败: {e}", exc_info=True)

            end_time = datetime.now()
            processing_time = (end_time - start_time).total_seconds()

            # 创建失败结果
            failed_result = EvaluationResult(
                evaluator_type=EvaluatorType.AUTOGEN,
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
                processing_time_ms=processing_time * 1000,  # 转换为毫秒
            )

    def _convert_request_to_evaluator_params(
        self, request: EvaluationRequest
    ) -> tuple[dict[str, Any], Any, pd.DataFrame]:
        """
        将EvaluationRequest转换为StrategyEvaluator.evaluate的参数格式

        Args:
            request: 标准化评估请求

        Returns:
            tuple: (strategy_config, trader_type, market_data)
        """
        # 提取策略配置
        if hasattr(request.strategy_instance, "get_config"):
            strategy_config = request.strategy_instance.get_config()
        elif hasattr(request.strategy_instance, "config"):
            strategy_config = request.strategy_instance.config
        else:
            # 如果策略实例没有配置，使用默认配置
            strategy_config = {
                "name": getattr(request.strategy_instance, "name", "unknown_strategy"),
                "parameters": getattr(request.strategy_instance, "parameters", {}),
            }

        # 提取交易者类型
        from core.enums import TraderType

        trader_type = getattr(request.strategy_instance, "trader_type", TraderType.TREND)

        # 转换市场数据格式
        market_data = request.market_data
        if market_data is None:
            # 如果没有提供市场数据，创建空的DataFrame
            market_data = pd.DataFrame()

        return strategy_config, trader_type, market_data

    def _convert_evaluator_result_to_standard(
        self, raw_result: dict[str, Any], request: EvaluationRequest
    ) -> EvaluationResult:
        """
        将StrategyEvaluator的返回值转换为标准EvaluationResult格式

        Args:
            raw_result: StrategyEvaluator的原始返回值
            request: 原始评估请求

        Returns:
            EvaluationResult: 标准化评估结果
        """
        # 提取基础性能指标
        base_metrics = BasePerformanceMetrics(
            total_return=raw_result.get("total_return", 0.0),
            annual_return=raw_result.get("annual_return", 0.0),
            max_drawdown=raw_result.get("max_drawdown", 0.0),
            volatility=raw_result.get("volatility", 0.0),
            sharpe_ratio=raw_result.get("sharpe_ratio", 0.0),
            win_rate=raw_result.get("win_rate", 0.0),
            total_trades=raw_result.get("total_trades", 0),
        )

        # 提取上下文性能指标
        contextual_metrics = ContextualPerformanceMetrics(
            alpha=raw_result.get("alpha", 0.0),
            volatility_adaptation=raw_result.get("volatility_adaptation", 0.0),
            trade_efficiency=raw_result.get("trade_efficiency", 0.0),
        )

        # 提取新颖性指标
        novelty_metrics = NoveltyMetrics(novelty_score=raw_result.get("novelty_score", 0.0))

        # 计算综合适应度
        overall_fitness = raw_result.get("fitness", 0.0)
        if overall_fitness == 0.0:
            # 如果没有直接的fitness值，使用trader_fitness
            overall_fitness = raw_result.get("trader_fitness", 0.0)

        return EvaluationResult(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=request.config.evaluation_mode,
            success=True,
            base_metrics=base_metrics,
            contextual_metrics=contextual_metrics,
            novelty_metrics=novelty_metrics,
            overall_fitness=overall_fitness,
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            metadata={"raw_strategy_data": raw_result},  # 保留原始数据以备后用
        )

    def validate_config(self, config) -> dict:
        """
        验证配置是否适用于StrategyEvaluator

        Args:
            config: 评估配置

        Returns:
            dict: 包含is_valid和errors字段的验证结果
        """
        # 调用基类验证
        base_result = super().validate_config(config)
        if not base_result["is_valid"]:
            return base_result

        errors = []

        # StrategyEvaluator特定验证
        if hasattr(config, "initial_capital") and config.initial_capital <= 0:
            errors.append("初始资金必须大于0")

        return {"is_valid": len(errors) == 0, "errors": errors}
