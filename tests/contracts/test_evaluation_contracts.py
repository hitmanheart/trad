"""
评估契约测试

验证evaluation_contracts.py中定义的数据类的完整性、一致性和契约遵守情况。

测试覆盖：
1. 数据类字段完整性
2. 类型注解正确性
3. 默认值合理性
4. 序列化/反序列化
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
    """统一性能指标测试（35字段）"""

    def test_default_initialization(self):
        """测试默认初始化"""
        metrics = PerformanceMetrics()

        # 收益指标
        assert metrics.total_return == 0.0
        assert metrics.annualized_return == 0.0
        assert metrics.cumulative_return == 0.0
        
        # 风险指标
        assert metrics.volatility == 0.0
        assert metrics.max_drawdown == 0.0
        assert metrics.var_95 == 0.0
        assert metrics.cvar_95 == 0.0
        assert metrics.downside_deviation == 0.0
        
        # 效率指标
        assert metrics.sharpe_ratio == 0.0
        assert metrics.sortino_ratio == 0.0
        assert metrics.calmar_ratio == 0.0
        assert metrics.information_ratio == 0.0
        
        # 稳定性指标
        assert metrics.win_rate == 0.0
        assert metrics.profit_factor == 0.0
        assert metrics.recovery_factor == 0.0
        assert metrics.stability_ratio == 0.0
        assert metrics.consistency_score == 0.0
        assert metrics.stability_score == 0.0
        
        # 行为指标
        assert metrics.trade_frequency == 0.0
        assert metrics.avg_holding_period == 0.0
        assert metrics.turnover_rate == 0.0
        
        # 相对指标
        assert metrics.alpha == 0.0
        assert metrics.beta == 0.0
        assert metrics.tracking_error == 0.0
        
        # 交易统计指标
        assert metrics.total_trades == 0
        assert metrics.winning_trades == 0
        assert metrics.losing_trades == 0
        assert metrics.avg_trade_duration == 0.0
        
        # 适应性指标
        assert metrics.volatility_adaptation == 0.0
        assert metrics.trend_adaptation == 0.0
        assert metrics.trade_efficiency == 0.0
        assert metrics.position_efficiency == 0.0
        
        # 新颖性指标
        assert metrics.novelty_score == 0.0
        assert metrics.diversity_score == 0.0
        assert metrics.innovation_index == 0.0

    def test_custom_initialization(self):
        """测试自定义初始化"""
        metrics = PerformanceMetrics(
            total_return=0.15,
            annualized_return=0.12,
            cumulative_return=0.15,
            volatility=0.18,
            max_drawdown=0.08,
            var_95=0.025,
            cvar_95=0.035,
            downside_deviation=0.12,
            sharpe_ratio=0.67,
            sortino_ratio=0.85,
            calmar_ratio=1.5,
            information_ratio=0.45,
            win_rate=0.55,
            profit_factor=1.8,
            recovery_factor=2.5,
            stability_ratio=0.75,
            consistency_score=0.75,
            stability_score=0.8,
            trade_frequency=0.3,
            avg_holding_period=15.0,
            turnover_rate=0.4,
            alpha=0.03,
            beta=0.95,
            tracking_error=0.05,
            total_trades=120,
            winning_trades=66,
            losing_trades=54,
            avg_trade_duration=15.0,
            volatility_adaptation=0.8,
            trend_adaptation=0.7,
            trade_efficiency=0.85,
            position_efficiency=0.9,
            novelty_score=0.6,
            diversity_score=0.7,
            innovation_index=0.65,
        )

        # 验证所有字段都正确设置
        assert metrics.total_return == 0.15
        assert metrics.annualized_return == 0.12
        assert metrics.cumulative_return == 0.15
        assert metrics.volatility == 0.18
        assert metrics.max_drawdown == 0.08
        assert metrics.var_95 == 0.025
        assert metrics.cvar_95 == 0.035
        assert metrics.downside_deviation == 0.12
        assert metrics.sharpe_ratio == 0.67
        assert metrics.sortino_ratio == 0.85
        assert metrics.calmar_ratio == 1.5
        assert metrics.information_ratio == 0.45
        assert metrics.win_rate == 0.55
        assert metrics.profit_factor == 1.8
        assert metrics.recovery_factor == 2.5
        assert metrics.stability_ratio == 0.75
        assert metrics.consistency_score == 0.75
        assert metrics.stability_score == 0.8
        assert metrics.trade_frequency == 0.3
        assert metrics.avg_holding_period == 15.0
        assert metrics.turnover_rate == 0.4
        assert metrics.alpha == 0.03
        assert metrics.beta == 0.95
        assert metrics.tracking_error == 0.05
        assert metrics.total_trades == 120
        assert metrics.winning_trades == 66
        assert metrics.losing_trades == 54
        assert metrics.avg_trade_duration == 15.0
        assert metrics.volatility_adaptation == 0.8
        assert metrics.trend_adaptation == 0.7
        assert metrics.trade_efficiency == 0.85
        assert metrics.position_efficiency == 0.9
        assert metrics.consistency_score == 0.75
        assert metrics.stability_score == 0.8
        assert metrics.novelty_score == 0.6
        assert metrics.diversity_score == 0.7
        assert metrics.innovation_index == 0.65

    def test_field_types(self):
        """测试字段类型"""
        metrics = PerformanceMetrics()

        # 浮点数字段
        float_fields = [
            'total_return', 'annualized_return', 'cumulative_return',
            'volatility', 'max_drawdown', 'var_95', 'cvar_95', 'downside_deviation',
            'sharpe_ratio', 'sortino_ratio', 'calmar_ratio', 'information_ratio',
            'win_rate', 'profit_factor', 'recovery_factor', 'stability_ratio',
            'consistency_score', 'stability_score', 'trade_frequency', 'avg_holding_period',
            'turnover_rate', 'alpha', 'beta', 'tracking_error',
            'avg_trade_duration', 'volatility_adaptation', 'trend_adaptation',
            'trade_efficiency', 'position_efficiency', 'novelty_score',
            'diversity_score', 'innovation_index'
        ]
        
        for field in float_fields:
            assert isinstance(getattr(metrics, field), (int, float))

        # 整数字段
        int_fields = ['total_trades', 'winning_trades', 'losing_trades']
        for field in int_fields:
            assert isinstance(getattr(metrics, field), int)

    def test_field_completeness(self):
        """测试字段完整性（确保35个字段都存在）"""
        metrics = PerformanceMetrics()
        
        expected_fields = [
            # 收益指标 (3个)
            'total_return', 'annualized_return', 'cumulative_return',
            # 风险指标 (5个)
            'volatility', 'max_drawdown', 'var_95', 'cvar_95', 'downside_deviation',
            # 效率指标 (4个)
            'sharpe_ratio', 'sortino_ratio', 'calmar_ratio', 'information_ratio',
            # 稳定性指标 (6个)
            'win_rate', 'profit_factor', 'recovery_factor', 'stability_ratio',
            'consistency_score', 'stability_score',
            # 行为指标 (4个)
            'trade_frequency', 'avg_holding_period', 'turnover_rate',
            # 相对指标 (3个)
            'alpha', 'beta', 'tracking_error',
            # 交易统计指标 (4个)
            'total_trades', 'winning_trades', 'losing_trades', 'avg_trade_duration',
            # 适应性指标 (3个)
            'volatility_adaptation', 'trend_adaptation', 'trade_efficiency',
            # 新颖性指标 (3个)
            'position_efficiency', 'novelty_score', 'diversity_score', 'innovation_index'
        ]
        
        # 验证总共35个字段
        assert len(expected_fields) == 35
        
        # 验证所有字段都存在
        for field in expected_fields:
            assert hasattr(metrics, field), f"缺少字段: {field}"

    def test_reasonable_defaults(self):
        """测试默认值的合理性"""
        metrics = PerformanceMetrics()

        # Beta默认为0.0（与实际类定义一致）
        assert metrics.beta == 0.0

        # 其他数值字段默认为0.0
        zero_default_fields = [
            'total_return', 'annualized_return', 'cumulative_return',
            'volatility', 'max_drawdown', 'var_95', 'cvar_95', 'downside_deviation',
            'sharpe_ratio', 'sortino_ratio', 'calmar_ratio', 'information_ratio',
            'win_rate', 'profit_factor', 'recovery_factor', 'stability_ratio',
            'consistency_score', 'stability_score', 'trade_frequency', 'avg_holding_period',
            'turnover_rate', 'alpha', 'beta', 'tracking_error',
            'avg_trade_duration', 'volatility_adaptation', 'trend_adaptation',
            'trade_efficiency', 'position_efficiency', 'novelty_score',
            'diversity_score', 'innovation_index'
        ]

        for field in zero_default_fields:
            assert getattr(metrics, field) == 0.0

        # 整数字段默认为0
        assert metrics.total_trades == 0
        assert metrics.winning_trades == 0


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
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        assert config.initial_capital == 100000.0
        assert config.benchmark_symbol is None
        assert config.risk_free_rate == 0.03
        assert config.commission == 0.001
        assert config.slippage == 0.001
        assert config.save_portfolio_history is True
        assert config.save_trade_history is True
        assert config.generate_report is True

    def test_post_init_processing(self):
        """测试后处理逻辑"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="000003.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 验证字典字段被正确初始化
        assert isinstance(config.strategy_config, dict)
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

        assert config.evaluator_type in [
            EvaluatorType.SSOT,
            EvaluatorType.BACKTEST,
            EvaluatorType.AUTOGEN,
        ]
        assert config.evaluation_mode in [
            EvaluationMode.TRAINING,
            EvaluationMode.VALIDATION,
            EvaluationMode.TESTING,
            EvaluationMode.PRODUCTION,
        ]


class TestEvaluationResult:
    """评估结果测试"""

    def test_default_initialization(self):
        """测试默认初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        assert result.evaluator_type == EvaluatorType.SSOT
        assert result.evaluation_mode == EvaluationMode.TRAINING
        assert result.success is True
        assert result.error_message is None
        assert result.overall_fitness == 0.0

    def test_nested_metrics_initialization(self):
        """测试嵌套指标初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST, evaluation_mode=EvaluationMode.VALIDATION
        )

        # 验证嵌套对象被正确初始化
        assert isinstance(result.performance_metrics, PerformanceMetrics)

        # 验证列表字段被正确初始化
        assert isinstance(result.portfolio_history, list)
        assert isinstance(result.trade_history, list)
        assert len(result.portfolio_history) == 0
        assert len(result.trade_history) == 0

    def test_to_dict_conversion(self):
        """测试字典转换"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            success=True,
            overall_fitness=0.85,
        )

        result_dict = result.to_dict()

        # 验证基础字段
        assert result_dict["evaluator_type"] == "autogen_evaluator"
        assert result_dict["evaluation_mode"] == "testing"
        assert result_dict["success"] is True
        assert result_dict["overall_fitness"] == 0.85

        # 验证嵌套指标字段
        assert "performance_metrics" in result_dict

        # 验证指标字段结构
        performance_metrics = result_dict["performance_metrics"]
        assert "total_return" in performance_metrics
        assert "sharpe_ratio" in performance_metrics
        assert "win_rate" in performance_metrics

    def test_datetime_serialization(self):
        """测试日期时间序列化"""
        now = datetime.now()
        result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.PRODUCTION,
            evaluation_start_time=now,
            evaluation_end_time=now,
        )

        result_dict = result.to_dict()

        # 验证日期时间被正确序列化为ISO格式
        assert result_dict["evaluation_start_time"] == now.isoformat()
        assert result_dict["evaluation_end_time"] == now.isoformat()


class TestEvaluationRequest:
    """评估请求测试"""

    def test_basic_initialization(self):
        """测试基础初始化"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        request = EvaluationRequest(config=config)

        assert request.config == config
        assert request.strategy_instance is None
        assert request.market_data is None
        assert isinstance(request.population_phenotypes, list)
        assert len(request.population_phenotypes) == 0


class TestEvaluationResponse:
    """评估响应测试"""

    def test_success_check(self):
        """测试成功检查"""
        # 成功的结果
        success_result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            success=True,
            error_message=None,
        )

        success_response = EvaluationResponse(result=success_result)
        assert success_response.is_success() is True

        # 失败的结果
        error_result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            success=False,
            error_message="评估失败",
        )

        error_response = EvaluationResponse(result=error_result)
        assert error_response.is_success() is False

        # 成功但有错误消息的结果
        mixed_result = EvaluationResult(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            success=True,
            error_message="警告信息",
        )

        mixed_response = EvaluationResponse(result=mixed_result)
        assert mixed_response.is_success() is False  # 有错误消息就认为不成功


class TestContractConsistency:
    """契约一致性测试"""

    def test_evaluator_type_consistency(self):
        """测试评估器类型一致性"""
        # 验证所有评估器类型都有对应的字符串值
        expected_types = {"ssot_evaluator", "backtest_engine", "autogen_evaluator", "unified_evaluator"}
        actual_types = {e.value for e in EvaluatorType}

        assert actual_types == expected_types

    def test_evaluation_mode_consistency(self):
        """测试评估模式一致性"""
        # 验证所有评估模式都有对应的字符串值
        expected_modes = {
            "training", "validation", "testing", "production",
            "backtest", "forward_test", "cross_validation", "monte_carlo"
        }
        actual_modes = {m.value for m in EvaluationMode}

        assert actual_modes == expected_modes

    def test_metrics_field_consistency(self):
        """测试指标字段一致性"""
        # 创建完整的评估结果
        result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        result_dict = result.to_dict()

        # 验证performance_metrics字段存在
        assert "performance_metrics" in result_dict
        assert result_dict["performance_metrics"] is not None
        assert isinstance(result_dict["performance_metrics"], dict)

        # 验证统一性能指标字段完整性（35个字段）
        performance_fields = [
            # 收益指标
            "total_return",
            "annualized_return",
            "cumulative_return",
            
            # 风险指标
            "volatility",
            "max_drawdown",
            "var_95",
            "cvar_95",
            "downside_deviation",
            
            # 效率指标
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "information_ratio",
            
            # 稳定性指标
            "win_rate",
            "profit_factor",
            "recovery_factor",
            "stability_ratio",
            "consistency_score",
            "stability_score",
            
            # 行为指标
            "trade_frequency",
            "avg_holding_period",
            "turnover_rate",
            
            # 相对指标
            "alpha",
            "beta",
            "tracking_error",
            
            # 交易统计指标
            "total_trades",
            "winning_trades",
            "losing_trades",
            "avg_trade_duration",
            
            # 适应性指标
            "volatility_adaptation",
            "trend_adaptation",
            "trade_efficiency",
            "position_efficiency",
            
            # 新颖性指标
            "novelty_score",
            "diversity_score",
            "innovation_index"
        ]

        for field in performance_fields:
            assert field in result_dict["performance_metrics"], f"Missing field: {field}"
