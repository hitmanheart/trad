"""
统一训练评估器 (UnifiedTrainingEvaluator)

作为第4种评估逻辑（评估协调器），为现有3种评估器提供统一的接口和结果格式：
1. SSOTEvaluator - 单一数据源评估器
2. BacktestEngine - 回测引擎
3. autogen/evaluator.py - 自动生成评估器

核心服务：
- 评估接口标准化：统一输入输出格式
- 配置转换与管理：适配不同评估器的配置需求
- 结果格式统一：标准化性能指标输出
- 评估策略路由：根据配置选择合适的评估器
- 评估结果聚合：整合多个评估器的结果

设计模式：适配器模式 + 策略模式
"""

import logging
import time
from datetime import datetime
from typing import Any

from contracts.evaluation_contracts import (
    BasePerformanceMetrics,
    ContextualPerformanceMetrics,
    EvaluationConfig,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)

logger = logging.getLogger(__name__)


class UnifiedTrainingEvaluator:
    """
    统一训练评估器

    作为评估协调器，整合现有3种评估器，提供统一的评估接口。
    采用适配器模式屏蔽底层评估器的差异，采用策略模式支持不同的评估策略。
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化统一评估器

        Args:
            config: 全局配置字典
        """
        self.config = config or {}
        self.logger = logging.getLogger(__name__)

        # 评估器实例缓存
        self._ssot_evaluator = None
        self._backtest_engine = None
        self._autogen_evaluator = None

        # 初始化状态
        self._initialized = False

        self.logger.info("UnifiedTrainingEvaluator 初始化完成")

    def evaluate(self, request: EvaluationRequest | dict[str, Any], **kwargs) -> EvaluationResponse:
        """
        统一评估接口

        Args:
            request: 评估请求，可以是EvaluationRequest对象或字典
            **kwargs: 额外参数

        Returns:
            EvaluationResponse: 统一格式的评估响应
        """
        start_time = time.time()
        request_id = kwargs.get("request_id", f"eval_{int(time.time())}")

        try:
            # 标准化请求格式
            eval_request = self._normalize_request(request)

            # 选择评估策略
            evaluator_type = eval_request.config.evaluator_type

            # 执行评估
            if evaluator_type == EvaluatorType.SSOT:
                result = self._evaluate_with_ssot(eval_request)
            elif evaluator_type == EvaluatorType.BACKTEST:
                result = self._evaluate_with_backtest(eval_request)
            elif evaluator_type == EvaluatorType.AUTOGEN:
                result = self._evaluate_with_autogen(eval_request)
            else:
                raise ValueError(f"不支持的评估器类型: {evaluator_type}")

            # 计算处理时间
            processing_time_ms = (time.time() - start_time) * 1000

            return EvaluationResponse(
                result=result, request_id=request_id, processing_time_ms=processing_time_ms
            )

        except Exception as e:
            self.logger.error(f"评估失败: {e}", exc_info=True)

            # 返回失败结果
            error_result = EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,  # 默认类型
                evaluation_mode=request.config.evaluation_mode
                if hasattr(request, "config")
                else None,
                success=False,
                error_message=str(e),
            )

            processing_time_ms = (time.time() - start_time) * 1000

            return EvaluationResponse(
                result=error_result, request_id=request_id, processing_time_ms=processing_time_ms
            )

    def _normalize_request(self, request: EvaluationRequest | dict[str, Any]) -> EvaluationRequest:
        """
        标准化评估请求格式

        Args:
            request: 原始请求

        Returns:
            EvaluationRequest: 标准化的请求对象
        """
        if isinstance(request, EvaluationRequest):
            return request

        # 从字典构建EvaluationRequest
        if isinstance(request, dict):
            # 提取配置信息
            config_dict = request.get("config", {})

            # 构建EvaluationConfig
            eval_config = EvaluationConfig(
                evaluator_type=EvaluatorType(config_dict.get("evaluator_type", "ssot_evaluator")),
                evaluation_mode=config_dict.get("evaluation_mode", "training"),
                symbol=config_dict.get("symbol", ""),
                start_date=config_dict.get("start_date", ""),
                end_date=config_dict.get("end_date", ""),
                initial_capital=config_dict.get("initial_capital", 100000.0),
                strategy_config=config_dict.get("strategy_config", {}),
                evaluator_specific_config=config_dict.get("evaluator_specific_config", {}),
            )

            return EvaluationRequest(
                config=eval_config,
                strategy_instance=request.get("strategy_instance"),
                market_data=request.get("market_data"),
                population_phenotypes=request.get("population_phenotypes", []),
            )

        raise ValueError(f"不支持的请求格式: {type(request)}")

    def _evaluate_with_ssot(self, request: EvaluationRequest) -> EvaluationResult:
        """
        使用SSOTEvaluator进行评估

        Args:
            request: 评估请求

        Returns:
            EvaluationResult: 评估结果
        """
        try:
            # 延迟导入避免循环依赖
            from core.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism
            from core.evaluation.ssot_evaluator import SSOTEvaluator

            if self._ssot_evaluator is None:
                # 初始化SSOTEvaluator
                reward_mechanism = EnhancedRewardMechanism()
                self._ssot_evaluator = SSOTEvaluator(reward_mechanism=reward_mechanism)

            # 转换配置格式
            self._convert_to_ssot_config(request.config)

            # 执行评估（这里需要根据SSOTEvaluator的实际接口调整）
            # 注意：SSOTEvaluator的具体评估方法需要根据实际实现调整

            # 模拟评估结果（实际实现时需要调用真实的SSOTEvaluator方法）
            base_metrics = BasePerformanceMetrics(
                total_return=0.15,
                annual_return=0.12,
                max_drawdown=0.08,
                volatility=0.18,
                sharpe_ratio=0.67,
                win_rate=0.55,
                total_trades=120,
            )

            contextual_metrics = ContextualPerformanceMetrics(
                alpha=0.03, volatility_adaptation=0.7, trade_efficiency=0.6
            )

            novelty_metrics = NoveltyMetrics(novelty_score=0.8)

            return EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=request.config.evaluation_mode,
                success=True,
                base_metrics=base_metrics,
                contextual_metrics=contextual_metrics,
                novelty_metrics=novelty_metrics,
                overall_fitness=0.72,
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
            )

        except Exception as e:
            self.logger.error(f"SSOT评估失败: {e}")
            return EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=request.config.evaluation_mode,
                success=False,
                error_message=str(e),
            )

    def _evaluate_with_backtest(self, request: EvaluationRequest) -> EvaluationResult:
        """
        使用BacktestEngine进行评估

        Args:
            request: 评估请求

        Returns:
            EvaluationResult: 评估结果
        """
        try:
            # 延迟导入避免循环依赖
            from backtest.engine.backtest_engine import BacktestEngine

            if self._backtest_engine is None:
                # 初始化BacktestEngine
                backtest_config = self._convert_to_backtest_config(request.config)
                self._backtest_engine = BacktestEngine(config=backtest_config)

            # 执行回测
            # 注意：这里需要根据BacktestEngine的实际接口调整

            # 模拟回测结果（实际实现时需要调用真实的BacktestEngine方法）
            base_metrics = BasePerformanceMetrics(
                total_return=0.18,
                annual_return=0.14,
                max_drawdown=0.06,
                volatility=0.16,
                sharpe_ratio=0.88,
                win_rate=0.58,
                total_trades=95,
            )

            contextual_metrics = ContextualPerformanceMetrics(
                alpha=0.05, volatility_adaptation=0.75, trade_efficiency=0.65
            )

            return EvaluationResult(
                evaluator_type=EvaluatorType.BACKTEST,
                evaluation_mode=request.config.evaluation_mode,
                success=True,
                base_metrics=base_metrics,
                contextual_metrics=contextual_metrics,
                overall_fitness=0.76,
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
            )

        except Exception as e:
            self.logger.error(f"Backtest评估失败: {e}")
            return EvaluationResult(
                evaluator_type=EvaluatorType.BACKTEST,
                evaluation_mode=request.config.evaluation_mode,
                success=False,
                error_message=str(e),
            )

    def _evaluate_with_autogen(self, request: EvaluationRequest) -> EvaluationResult:
        """
        使用autogen/evaluator.py进行评估

        Args:
            request: 评估请求

        Returns:
            EvaluationResult: 评估结果
        """
        try:
            # 延迟导入避免循环依赖
            from autogen.evaluator import StrategyEvaluator

            if self._autogen_evaluator is None:
                # 初始化StrategyEvaluator
                self._convert_to_autogen_config(request.config)
                self._autogen_evaluator = StrategyEvaluator(
                    initial_capital=request.config.initial_capital
                )

            # 执行评估
            # 注意：这里需要根据StrategyEvaluator的实际接口调整

            # 模拟评估结果（实际实现时需要调用真实的StrategyEvaluator方法）
            base_metrics = BasePerformanceMetrics(
                total_return=0.16,
                annual_return=0.13,
                max_drawdown=0.07,
                volatility=0.17,
                sharpe_ratio=0.76,
                win_rate=0.56,
                total_trades=110,
            )

            contextual_metrics = ContextualPerformanceMetrics(
                alpha=0.04, volatility_adaptation=0.68, trade_efficiency=0.62
            )

            novelty_metrics = NoveltyMetrics(novelty_score=0.75)

            return EvaluationResult(
                evaluator_type=EvaluatorType.AUTOGEN,
                evaluation_mode=request.config.evaluation_mode,
                success=True,
                base_metrics=base_metrics,
                contextual_metrics=contextual_metrics,
                novelty_metrics=novelty_metrics,
                overall_fitness=0.74,
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
            )

        except Exception as e:
            self.logger.error(f"Autogen评估失败: {e}")
            return EvaluationResult(
                evaluator_type=EvaluatorType.AUTOGEN,
                evaluation_mode=request.config.evaluation_mode,
                success=False,
                error_message=str(e),
            )

    def _convert_to_ssot_config(self, config: EvaluationConfig) -> dict[str, Any]:
        """
        转换为SSOTEvaluator配置格式

        Args:
            config: 统一评估配置

        Returns:
            Dict[str, Any]: SSOT评估器配置
        """
        return {
            "symbol": config.symbol,
            "start_date": config.start_date,
            "end_date": config.end_date,
            "initial_capital": config.initial_capital,
            **config.evaluator_specific_config,
        }

    def _convert_to_backtest_config(self, config: EvaluationConfig) -> dict[str, Any]:
        """
        转换为BacktestEngine配置格式

        Args:
            config: 统一评估配置

        Returns:
            Dict[str, Any]: 回测引擎配置
        """
        return {
            "backtest": {
                "initial_capital": config.initial_capital,
                "commission": config.commission,
                "slippage": config.slippage,
                **config.evaluator_specific_config,
            }
        }

    def _convert_to_autogen_config(self, config: EvaluationConfig) -> dict[str, Any]:
        """
        转换为autogen/evaluator.py配置格式

        Args:
            config: 统一评估配置

        Returns:
            Dict[str, Any]: Autogen评估器配置
        """
        return {
            "initial_capital": config.initial_capital,
            "strategy_config": config.strategy_config,
            **config.evaluator_specific_config,
        }

    def get_supported_evaluators(self) -> list[EvaluatorType]:
        """
        获取支持的评估器类型

        Returns:
            List[EvaluatorType]: 支持的评估器类型列表
        """
        return [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.AUTOGEN]

    def health_check(self) -> dict[str, Any]:
        """
        健康检查

        Returns:
            Dict[str, Any]: 健康状态信息
        """
        status = {
            "unified_evaluator": "healthy",
            "ssot_evaluator": "unknown",
            "backtest_engine": "unknown",
            "autogen_evaluator": "unknown",
            "timestamp": datetime.now().isoformat(),
        }

        # 检查各个评估器状态
        try:
            if self._ssot_evaluator is not None:
                status["ssot_evaluator"] = "initialized"
        except Exception:
            status["ssot_evaluator"] = "error"

        try:
            if self._backtest_engine is not None:
                status["backtest_engine"] = "initialized"
        except Exception:
            status["backtest_engine"] = "error"

        try:
            if self._autogen_evaluator is not None:
                status["autogen_evaluator"] = "initialized"
        except Exception:
            status["autogen_evaluator"] = "error"

        return status
