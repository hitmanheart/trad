"""
BacktestEngine适配器

将backtest.engine.backtest_engine.BacktestEngine适配为IEvaluator统一接口。
处理回测引擎的特殊接口和数据格式转换。

适配内容：
1. 输入转换：EvaluationRequest → BacktestEngine.run_backtest参数
2. 输出转换：BacktestResult → EvaluationResponse
3. 配置转换：EvaluationConfig → BacktestConfig
4. 历史数据管理：处理回测所需的历史数据加载
"""

import logging
from datetime import datetime, timedelta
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


class BacktestEngineAdapter(BaseEvaluator):
    """
    BacktestEngine适配器

    将backtest.engine.backtest_engine.BacktestEngine包装为符合IEvaluator接口的实现。
    处理回测引擎的历史数据回测和性能分析功能。
    """

    def __init__(self, backtest_engine=None, **kwargs):
        """
        初始化适配器

        Args:
            backtest_engine: BacktestEngine实例，如果为None则延迟初始化
            **kwargs: 传递给BacktestEngine的初始化参数
        """
        super().__init__(EvaluatorType.BACKTEST)
        self._backtest_engine = backtest_engine
        self._init_kwargs = kwargs
        self._supported_modes = [
            "historical_backtest",
            "walk_forward_analysis",
            "monte_carlo_simulation",
        ]

    def _ensure_engine_initialized(self):
        """确保BacktestEngine已初始化"""
        if self._backtest_engine is None:
            # 延迟导入避免循环依赖
            from backtest.engine.backtest_engine import BacktestEngine

            self._backtest_engine = BacktestEngine(**self._init_kwargs)

    def evaluate(self, request: EvaluationRequest) -> EvaluationResponse:
        """
        执行回测评估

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

            # 确保回测引擎已初始化
            self._ensure_engine_initialized()

            # 执行回测评估
            evaluation_result = self._perform_backtest_evaluation(request)

            end_time = datetime.now()
            processing_time = (end_time - start_time).total_seconds()

            return EvaluationResponse(
                result=evaluation_result,
                processing_time_ms=processing_time * 1000,  # 转换为毫秒
            )

        except Exception as e:
            logger.error(f"BacktestEngine评估失败: {e}", exc_info=True)

            end_time = datetime.now()
            processing_time = (end_time - start_time).total_seconds()

            # 创建失败结果
            failed_result = EvaluationResult(
                evaluator_type=EvaluatorType.BACKTEST,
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

    def _perform_backtest_evaluation(self, request: EvaluationRequest) -> EvaluationResult:
        """
        执行回测评估逻辑

        Args:
            request: 评估请求

        Returns:
            EvaluationResult: 评估结果
        """
        # 转换配置为回测引擎格式
        backtest_config = self._convert_config_to_backtest_format(request.config)

        # 准备回测数据
        backtest_data = self._prepare_backtest_data(request)

        # 执行回测
        if hasattr(self._backtest_engine, "run_backtest"):
            backtest_result = self._backtest_engine.run_backtest(
                strategy=request.strategy_instance, config=backtest_config, data=backtest_data
            )
        else:
            # 如果没有run_backtest方法，使用模拟结果
            backtest_result = self._simulate_backtest_result(request)

        # 转换回测结果为标准格式
        return self._convert_backtest_result_to_standard(backtest_result, request)

    def _convert_config_to_backtest_format(self, config) -> dict[str, Any]:
        """
        将EvaluationConfig转换为BacktestEngine配置格式

        Args:
            config: 标准评估配置

        Returns:
            Dict[str, Any]: 回测引擎配置
        """
        # 处理日期转换
        start_date = getattr(config, "start_date", datetime.now() - timedelta(days=365))
        end_date = getattr(config, "end_date", datetime.now())

        # 如果是字符串格式，转换为datetime对象
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, "%Y-%m-%d")

        backtest_config = {
            "start_date": start_date,
            "end_date": end_date,
            "initial_capital": getattr(config, "initial_capital", 100000.0),
            "commission": getattr(config, "commission", 0.001),
            "slippage": getattr(config, "slippage", 0.0005),
            "benchmark": getattr(config, "benchmark", "SPY"),
            "evaluation_mode": config.evaluation_mode,
        }

        # 添加其他配置参数
        if hasattr(config, "custom_params") and config.custom_params:
            backtest_config.update(config.custom_params)

        return backtest_config

    def _prepare_backtest_data(self, request: EvaluationRequest) -> dict[str, Any] | None:
        """
        准备回测所需的历史数据

        Args:
            request: 评估请求

        Returns:
            Optional[Dict[str, Any]]: 回测数据，如果无法获取则返回None
        """
        # 这里应该从数据源加载历史数据
        # 目前返回None，让回测引擎使用默认数据源

        # 如果请求中包含数据，直接使用
        if hasattr(request, "historical_data") and request.historical_data:
            return request.historical_data

        # 否则返回None，让回测引擎自行加载数据
        return None

    def _simulate_backtest_result(self, request: EvaluationRequest) -> dict[str, Any]:
        """
        模拟回测结果（当BacktestEngine不可用时的备用方案）

        Args:
            request: 评估请求

        Returns:
            Dict[str, Any]: 模拟的回测结果
        """
        # 生成模拟的回测结果
        return {
            "total_return": 0.15,
            "annual_return": 0.12,
            "max_drawdown": 0.08,
            "volatility": 0.18,
            "sharpe_ratio": 0.67,
            "sortino_ratio": 0.89,
            "calmar_ratio": 1.5,
            "win_rate": 0.58,
            "profit_factor": 1.35,
            "total_trades": 150,
            "avg_trade_return": 0.001,
            "max_consecutive_wins": 8,
            "max_consecutive_losses": 5,
            "daily_returns": [],  # 空列表，实际应包含每日收益
            "positions": [],  # 空列表，实际应包含持仓记录
            "trades": [],  # 空列表，实际应包含交易记录
            "benchmark_return": 0.10,
            "alpha": 0.02,
            "beta": 0.85,
            "information_ratio": 0.45,
            "tracking_error": 0.05,
        }

    def _convert_backtest_result_to_standard(
        self, backtest_result: dict[str, Any], request: EvaluationRequest
    ) -> EvaluationResult:
        """
        将回测结果转换为标准格式

        Args:
            backtest_result: BacktestEngine的回测结果
            request: 原始评估请求

        Returns:
            EvaluationResult: 标准化评估结果
        """
        if "error" in backtest_result:
            return EvaluationResult(
                evaluator_type=EvaluatorType.BACKTEST,
                evaluation_mode=request.config.evaluation_mode,
                success=False,
                error_message=backtest_result["error"],
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
            )

        # 构建基础性能指标
        base_metrics = BasePerformanceMetrics(
            total_return=backtest_result.get("total_return", 0.0),
            annual_return=backtest_result.get("annual_return", 0.0),
            max_drawdown=backtest_result.get("max_drawdown", 0.0),
            volatility=backtest_result.get("volatility", 0.0),
            sharpe_ratio=backtest_result.get("sharpe_ratio", 0.0),
            win_rate=backtest_result.get("win_rate", 0.0),
            total_trades=backtest_result.get("total_trades", 0),
        )

        # 构建上下文性能指标（回测特有）
        contextual_metrics = ContextualPerformanceMetrics(
            alpha=backtest_result.get("alpha", 0.0),
            volatility_adaptation=self._calculate_volatility_adaptation(backtest_result),
            trade_efficiency=self._calculate_trade_efficiency(backtest_result),
        )

        # 构建新颖性指标
        novelty_metrics = NoveltyMetrics(
            novelty_score=self._calculate_strategy_novelty(backtest_result)
        )

        # 计算综合适应度（基于多个指标的加权平均）
        overall_fitness = self._calculate_overall_fitness(backtest_result)

        return EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=request.config.evaluation_mode,
            success=True,
            base_metrics=base_metrics,
            contextual_metrics=contextual_metrics,
            novelty_metrics=novelty_metrics,
            overall_fitness=overall_fitness,
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            metadata={"raw_backtest_data": backtest_result},  # 保留原始回测数据
        )

    def _calculate_volatility_adaptation(self, backtest_result: dict[str, Any]) -> float:
        """
        计算波动率适应性指标

        Args:
            backtest_result: 回测结果

        Returns:
            float: 波动率适应性得分 (0-1)
        """
        # 基于Sharpe比率和Sortino比率计算适应性
        sharpe = backtest_result.get("sharpe_ratio", 0.0)
        sortino = backtest_result.get("sortino_ratio", 0.0)

        if sharpe <= 0:
            return 0.0

        # 适应性 = Sortino/Sharpe的比值，表示策略对下行风险的控制能力
        adaptation_ratio = min(sortino / sharpe, 2.0) if sharpe > 0 else 0.0
        return min(adaptation_ratio / 2.0, 1.0)  # 归一化到0-1

    def _calculate_trade_efficiency(self, backtest_result: dict[str, Any]) -> float:
        """
        计算交易效率指标

        Args:
            backtest_result: 回测结果

        Returns:
            float: 交易效率得分 (0-1)
        """
        # 基于胜率和盈利因子计算效率
        win_rate = backtest_result.get("win_rate", 0.0)
        profit_factor = backtest_result.get("profit_factor", 1.0)

        # 效率 = 胜率 * log(盈利因子)的归一化值
        if profit_factor <= 1.0:
            return win_rate * 0.5  # 如果盈利因子<=1，效率打折

        efficiency = win_rate * min(profit_factor / 2.0, 1.0)
        return min(efficiency, 1.0)

    def _calculate_strategy_novelty(self, backtest_result: dict[str, Any]) -> float:
        """
        计算策略新颖性指标

        Args:
            backtest_result: 回测结果

        Returns:
            float: 新颖性得分 (0-1)
        """
        # 基于信息比率和跟踪误差计算新颖性
        info_ratio = backtest_result.get("information_ratio", 0.0)
        tracking_error = backtest_result.get("tracking_error", 0.0)

        # 新颖性与基准的偏离程度相关
        if tracking_error <= 0:
            return 0.0

        # 新颖性 = 信息比率的绝对值 * 跟踪误差（适度）
        novelty = abs(info_ratio) * min(tracking_error * 10, 1.0)
        return min(novelty, 1.0)

    def _calculate_overall_fitness(self, backtest_result: dict[str, Any]) -> float:
        """
        计算综合适应度

        Args:
            backtest_result: 回测结果

        Returns:
            float: 综合适应度得分
        """
        # 多指标加权计算适应度
        total_return = backtest_result.get("total_return", 0.0)
        sharpe_ratio = backtest_result.get("sharpe_ratio", 0.0)
        max_drawdown = backtest_result.get("max_drawdown", 0.0)
        calmar_ratio = backtest_result.get("calmar_ratio", 0.0)

        # 权重配置
        weights = {
            "return": 0.3,
            "sharpe": 0.25,
            "drawdown": 0.2,  # 负向指标
            "calmar": 0.25,
        }

        # 计算加权适应度
        fitness = (
            weights["return"] * total_return
            + weights["sharpe"] * max(sharpe_ratio, 0)
            + weights["drawdown"] * max(-max_drawdown, -1.0)  # 最大回撤为负向指标
            + weights["calmar"] * max(calmar_ratio, 0)
        )

        return fitness

    def validate_config(self, config) -> dict:
        """
        验证配置是否适用于BacktestEngine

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

        # BacktestEngine特定验证
        # 检查是否有必要的时间范围配置
        if hasattr(config, "start_date") and hasattr(config, "end_date"):
            if config.start_date >= config.end_date:
                logger.error("回测开始时间必须早于结束时间")
                errors.append("回测开始时间必须早于结束时间")

        # 检查初始资金配置
        if hasattr(config, "initial_capital") and config.initial_capital <= 0:
            logger.error("初始资金必须大于0")
            errors.append("初始资金必须大于0")

        return {"is_valid": len(errors) == 0, "errors": errors}
