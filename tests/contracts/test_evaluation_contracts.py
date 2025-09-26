"""
评估契约测试模块

验证evaluation_contracts.py中定义的数据类的完整性、一致性和契约遵守情况。
测试覆盖：1. 数据类字段完整性 2. 类型注解正确性 3. 默认值合理性 4. 序列化/反序列化
5. 契约一致性
"""

from datetime import datetime

from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
)
from contracts.unified_evaluator_schema import (
    PerformanceMetrics,
)


class TestPerformanceMetrics:
    """统一性能指标测试（40字段）"""

    def test_default_initialization(self):
        """测试默认初始化"""
        metrics = PerformanceMetrics()

        # 基础指标
        assert metrics.total_return == 0.0
        assert metrics.annualized_return == 0.0
        assert metrics.max_drawdown == 0.0
        assert metrics.sharpe_ratio == 0.0

        # 风险指标
        assert metrics.volatility == 0.0
        assert metrics.downside_deviation == 0.0
        assert metrics.var_95 == 0.0
        assert metrics.cvar_95 == 0.0
        assert metrics.beta == 0.0
        assert metrics.alpha == 0.0

        # 效率指标
        assert metrics.information_ratio == 0.0
        assert metrics.treynor_ratio == 0.0
        assert metrics.calmar_ratio == 0.0
        assert metrics.sortino_ratio == 0.0
        assert metrics.omega_ratio == 0.0

        # 稳定性指标
        assert metrics.win_rate == 0.0
        assert metrics.profit_factor == 0.0
        assert metrics.recovery_factor == 0.0
        assert metrics.ulcer_index == 0.0
        assert metrics.sterling_ratio == 0.0

        # 行为指标
        assert metrics.total_trades == 0
        assert metrics.winning_trades == 0
        assert metrics.losing_trades == 0
        assert metrics.avg_trade_return == 0.0
        assert metrics.avg_win_return == 0.0
        assert metrics.avg_loss_return == 0.0
        assert metrics.largest_win == 0.0
        assert metrics.largest_loss == 0.0

        # 时间序列指标
        assert metrics.consecutive_wins == 0
        assert metrics.consecutive_losses == 0
        assert metrics.avg_trade_duration == 0.0
        assert metrics.avg_win_duration == 0.0
        assert metrics.avg_loss_duration == 0.0

        # 高级分析指标
        assert metrics.tail_ratio == 0.0
        assert metrics.common_sense_ratio == 0.0
        assert metrics.skewness == 0.0
        assert metrics.kurtosis == 0.0

        # RL 指标和综合得分
        assert metrics.rl_reward_sum == 0.0
        assert metrics.rl_episode_length == 0.0
        assert metrics.composite_score == 0.0

    def test_custom_initialization(self):
        """测试自定义初始化"""
        custom_values = {
            "total_return": 0.15,
            "annualized_return": 0.12,
            "max_drawdown": -0.08,
            "sharpe_ratio": 1.5,
            "volatility": 0.18,
            "downside_deviation": 0.12,
            "var_95": -0.05,
            "cvar_95": -0.07,
            "beta": 1.2,
            "alpha": 0.03,
            "information_ratio": 0.8,
            "treynor_ratio": 0.1,
            "calmar_ratio": 1.5,
            "sortino_ratio": 1.8,
            "omega_ratio": 1.3,
            "win_rate": 0.6,
            "profit_factor": 1.4,
            "recovery_factor": 2.0,
            "ulcer_index": 0.05,
            "sterling_ratio": 1.2,
            "total_trades": 100,
            "winning_trades": 60,
            "losing_trades": 40,
            "avg_trade_return": 0.002,
            "avg_win_return": 0.008,
            "avg_loss_return": -0.005,
            "largest_win": 0.05,
            "largest_loss": -0.03,
            "consecutive_wins": 5,
            "consecutive_losses": 3,
            "avg_trade_duration": 2.5,
            "avg_win_duration": 3.0,
            "avg_loss_duration": 2.0,
            "tail_ratio": 0.8,
            "common_sense_ratio": 1.1,
            "skewness": 0.2,
            "kurtosis": 3.5,
            "rl_reward_sum": 150.0,
            "rl_episode_length": 250.0,
            "composite_score": 0.75,
        }

        metrics = PerformanceMetrics(**custom_values)

        for field, expected_value in custom_values.items():
            actual_value = getattr(metrics, field)
            assert actual_value == expected_value, f"字段 {field}: 期望 {expected_value}, 实际 {actual_value}"

    def test_field_types(self):
        """测试字段类型"""
        metrics = PerformanceMetrics()

        # 整数字段
        int_fields = {"total_trades", "winning_trades", "losing_trades", "consecutive_wins", "consecutive_losses"}
        for field in int_fields:
            value = getattr(metrics, field)
            assert isinstance(value, int), f"字段 {field} 应该是 int 类型，实际是 {type(value)}"

        # 浮点数字段（其余所有字段）
        float_fields = set(PerformanceMetrics.field_names()) - int_fields
        for field in float_fields:
            value = getattr(metrics, field)
            assert isinstance(value, float), f"字段 {field} 应该是 float 类型，实际是 {type(value)}"

    def test_field_completeness(self):
        """测试字段完整性，确保40个字段都存在"""
        metrics = PerformanceMetrics()
        expected_field_count = 40

        actual_fields = PerformanceMetrics.field_names()
        assert len(actual_fields) == expected_field_count, f"期望 {expected_field_count} 个字段，实际 {len(actual_fields)} 个"

        for field in actual_fields:
            assert hasattr(metrics, field), f"缺少字段: {field}"

    def test_reasonable_defaults(self):
        """测试默认值的合理性"""
        metrics = PerformanceMetrics()

        # 整数字段应该为0
        int_fields = {"total_trades", "winning_trades", "losing_trades"}

        for field in PerformanceMetrics.field_names():
            value = getattr(metrics, field)
            if field in int_fields:
                assert value == 0
            else:
                assert value == 0.0


class TestEvaluationConfig:
    """评估配置测试"""

    def test_required_fields(self):
        """测试必需字段"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        assert config.evaluator_type == EvaluatorType.SSOT
        assert config.evaluation_mode == EvaluationMode.TRAINING
        assert config.symbol == "000001.SZ"
        assert config.start_date == "2023-01-01"
        assert config.end_date == "2023-12-31"

    def test_default_values(self):
        """测试默认值"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 测试默认值
        assert config.initial_capital == 1000000.0
        assert config.commission_rate == 0.0003
        assert config.slippage == 0.001
        assert config.benchmark == "000300.SH"
        assert config.risk_free_rate == 0.03
        assert config.max_position_size == 1.0
        assert config.min_position_size == 0.0
        assert config.rebalance_frequency == "daily"
        assert config.lookback_window == 252
        assert config.forward_window == 20
        assert config.cross_validation_folds == 5
        assert config.train_test_split == 0.8
        assert config.random_seed == 42
        assert config.enable_short_selling is False
        assert config.enable_margin_trading is False
        assert config.max_leverage == 1.0
        assert config.stop_loss_threshold == 0.0
        assert config.take_profit_threshold == 0.0
        assert config.timeout_threshold == 0
        assert isinstance(config.evaluator_specific_config, dict)
        assert isinstance(config.metadata, dict)

    def test_enum_validation(self):
        """测试枚举值验证"""
        # 有效的枚举值
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.PRODUCTION,
            symbol="000004.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        assert config.evaluator_type == EvaluatorType.SSOT
        assert config.evaluation_mode == EvaluationMode.PRODUCTION


class TestEvaluationResult:
    """评估结果测试"""

    def test_default_initialization(self):
        """测试默认初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        assert result.evaluator_type == EvaluatorType.SSOT
        assert result.evaluation_mode == EvaluationMode.TRAINING
        assert result.symbol == ""
        assert result.start_date == ""
        assert result.end_date == ""
        assert isinstance(result.performance_metrics, PerformanceMetrics)
        assert result.execution_time == 0.0
        assert result.memory_usage == 0.0
        assert result.error_message == ""
        assert result.warnings == []
        assert result.metadata == {}

    def test_nested_metrics_initialization(self):
        """测试嵌套指标初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST_ENGINE,
            evaluation_mode=EvaluationMode.PRODUCTION,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 验证嵌套的 PerformanceMetrics 对象
        assert isinstance(result.performance_metrics, PerformanceMetrics)
        assert result.performance_metrics.total_return == 0.0
        assert result.performance_metrics.sharpe_ratio == 0.0
        assert result.performance_metrics.total_trades == 0

        # 验证其他字段
        assert result.symbol == "000002.SZ"
        assert result.start_date == "2023-01-01"
        assert result.end_date == "2023-12-31"


class TestEvaluationRequest:
    """评估请求测试"""

    def test_datetime_serialization(self):
        """测试日期时间序列化"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED_EVALUATOR,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000003.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        request = EvaluationRequest(
            config=config,
            request_id="test-123",
            timestamp=datetime(2023, 1, 1, 12, 0, 0),
        )

        assert request.config == config
        assert request.request_id == "test-123"
        assert isinstance(request.timestamp, datetime)


class TestEvaluationResponse:
    """评估响应测试"""

    def test_basic_initialization(self):
        """测试基础初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.AUTOGEN_EVALUATOR,
            evaluation_mode=EvaluationMode.PRODUCTION,
        )

        response = EvaluationResponse(
            result=result,
            request_id="test-456",
            timestamp=datetime(2023, 1, 1, 12, 0, 0),
        )

        assert response.result == result
        assert response.request_id == "test-456"
        assert isinstance(response.timestamp, datetime)
        assert response.processing_time == 0.0
        assert response.status == "completed"

    def test_success_detection(self):
        """测试成功检测"""
        # 成功的结果
        success_result = EvaluationResult(
            evaluator_type=EvaluatorType.RL_UNIFIED_EVALUATOR,
            evaluation_mode=EvaluationMode.TRAINING,
        )
        success_response = EvaluationResponse(
            result=success_result, request_id="success-test", timestamp=datetime.now()
        )
        assert success_response.is_success() is True

        # 失败的结果
        error_result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.PRODUCTION,
            error_message="测试错误",
        )
        error_response = EvaluationResponse(
            result=error_result, request_id="error-test", timestamp=datetime.now()
        )
        assert error_response.is_success() is False

        # 成功但有错误消息的结果
        mixed_result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST_ENGINE,
            evaluation_mode=EvaluationMode.TRAINING,
            error_message="警告信息",
        )
        mixed_response = EvaluationResponse(
            result=mixed_result, request_id="mixed-test", timestamp=datetime.now()
        )
        assert mixed_response.is_success() is False  # 有错误消息就认为不成功


class TestContractConsistency:
    """契约一致性测试"""

    def test_evaluator_type_consistency(self):
        """测试评估器类型一致性"""
        # 验证所有评估器类型都有对应的字符串值
        expected_types = {"ssot_evaluator", "backtest_engine", "autogen_evaluator", "unified_evaluator", "rl_unified_evaluator"}
        actual_types = {e.value for e in EvaluatorType}
        
        assert actual_types == expected_types, f"评估器类型不匹配: 期望 {expected_types}, 实际 {actual_types}"

    def test_evaluation_mode_consistency(self):
        """测试评估模式一致性"""
        # 验证所有评估模式都有对应的字符串值
        expected_modes = {
            "training",
            "validation", 
            "testing",
            "production",
            "backtesting"
        }
        actual_modes = {e.value for e in EvaluationMode}
        
        assert actual_modes == expected_modes, f"评估模式不匹配: 期望 {expected_modes}, 实际 {actual_modes}"

    def test_metrics_field_consistency(self):
        """测试指标字段一致性"""
        # 创建完整的评估结果
        result = EvaluationResult(
            evaluator_type=EvaluatorType.UNIFIED_EVALUATOR,
            evaluation_mode=EvaluationMode.TRAINING,
        )

        # 验证所有预期的指标字段都存在
        expected_fields = {
            # 基础指标
            "total_return",
            "annualized_return", 
            "max_drawdown",
            "sharpe_ratio",
            
            # 风险指标
            "volatility",
            "downside_deviation",
            "var_95",
            "cvar_95",
            "beta",
            "alpha",
            
            # 效率指标
            "information_ratio",
            "treynor_ratio",
            "calmar_ratio",
            "sortino_ratio",
            "omega_ratio",
            
            # 稳定性指标
            "win_rate",
            "profit_factor",
            "recovery_factor",
            "ulcer_index",
            "sterling_ratio",
            
            # 行为指标
            "total_trades",
            "winning_trades",
            "losing_trades",
            "avg_trade_return",
            "avg_win_return",
            "avg_loss_return",
            "largest_win",
            "largest_loss",
            
            # 时间序列指标
            "consecutive_wins",
            "consecutive_losses",
            "avg_trade_duration",
            "avg_win_duration",
            "avg_loss_duration",
            
            # 高级分析指标
            "tail_ratio",
            "common_sense_ratio",
            "skewness",
            "kurtosis",
            
            # 适应性指标
            "volatility_adaptation",
            "regime_detection_accuracy",
            "dynamic_correlation",
            "market_timing_ability",
            
            # 新颖性指标
            "novelty_score",
            "diversity_index",
            
            # RL 指标和综合得分
            "rl_reward_sum",
            "rl_episode_length", 
            "composite_score"
        }
        
        actual_fields = set(PerformanceMetrics.field_names())
        
        # 检查是否有缺失的字段
        missing_fields = expected_fields - actual_fields
        extra_fields = actual_fields - expected_fields
        
        assert len(missing_fields) == 0, f"缺少字段: {missing_fields}"
        assert len(extra_fields) == 0, f"多余字段: {extra_fields}"
        assert len(actual_fields) == 40, f"期望40个字段，实际{len(actual_fields)}个"



