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
    BasePerformanceMetrics,
    ContextualPerformanceMetrics,
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)


class TestBasePerformanceMetrics:
    """基础性能指标测试"""

    def test_default_initialization(self):
        """测试默认初始化"""
        metrics = BasePerformanceMetrics()

        assert metrics.total_return == 0.0
        assert metrics.annual_return == 0.0
        assert metrics.max_drawdown == 0.0
        assert metrics.volatility == 0.0
        assert metrics.sharpe_ratio == 0.0
        assert metrics.calmar_ratio == 0.0
        assert metrics.win_rate == 0.0
        assert metrics.profit_factor == 0.0
        assert metrics.total_trades == 0
        assert metrics.winning_trades == 0
        assert metrics.losing_trades == 0

    def test_custom_initialization(self):
        """测试自定义初始化"""
        metrics = BasePerformanceMetrics(
            total_return=0.15, sharpe_ratio=1.2, total_trades=100, winning_trades=60
        )

        assert metrics.total_return == 0.15
        assert metrics.sharpe_ratio == 1.2
        assert metrics.total_trades == 100
        assert metrics.winning_trades == 60
        # 未设置的字段应为默认值
        assert metrics.annual_return == 0.0
        assert metrics.losing_trades == 0

    def test_field_types(self):
        """测试字段类型"""
        metrics = BasePerformanceMetrics()

        # 浮点数字段
        assert isinstance(metrics.total_return, float)
        assert isinstance(metrics.sharpe_ratio, float)
        assert isinstance(metrics.win_rate, float)

        # 整数字段
        assert isinstance(metrics.total_trades, int)
        assert isinstance(metrics.winning_trades, int)
        assert isinstance(metrics.losing_trades, int)


class TestContextualPerformanceMetrics:
    """情境性能指标测试"""

    def test_default_initialization(self):
        """测试默认初始化"""
        metrics = ContextualPerformanceMetrics()

        assert metrics.alpha == 0.0
        assert metrics.beta == 1.0
        assert metrics.volatility_adaptation == 0.5
        assert metrics.trend_adaptation == 0.5
        assert metrics.trade_efficiency == 0.5
        assert metrics.position_efficiency == 0.5
        assert metrics.consistency_score == 0.5
        assert metrics.stability_score == 0.5

    def test_reasonable_defaults(self):
        """测试默认值的合理性"""
        metrics = ContextualPerformanceMetrics()

        # Beta默认为1.0（市场敏感度）
        assert metrics.beta == 1.0

        # 其他指标默认为中性值0.5
        neutral_fields = [
            "volatility_adaptation",
            "trend_adaptation",
            "trade_efficiency",
            "position_efficiency",
            "consistency_score",
            "stability_score",
        ]

        for field in neutral_fields:
            assert getattr(metrics, field) == 0.5


class TestNoveltyMetrics:
    """新颖性指标测试"""

    def test_default_initialization(self):
        """测试默认初始化"""
        metrics = NoveltyMetrics()

        assert metrics.novelty_score == 0.5
        assert metrics.diversity_score == 0.5
        assert metrics.innovation_index == 0.5

    def test_score_range_validity(self):
        """测试分数范围有效性（应在0-1之间）"""
        metrics = NoveltyMetrics(novelty_score=0.8, diversity_score=0.3, innovation_index=0.9)

        # 验证分数在合理范围内
        assert 0.0 <= metrics.novelty_score <= 1.0
        assert 0.0 <= metrics.diversity_score <= 1.0
        assert 0.0 <= metrics.innovation_index <= 1.0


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
        assert isinstance(result.base_metrics, BasePerformanceMetrics)
        assert isinstance(result.contextual_metrics, ContextualPerformanceMetrics)
        assert isinstance(result.novelty_metrics, NoveltyMetrics)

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
        assert "base_metrics" in result_dict
        assert "contextual_metrics" in result_dict
        assert "novelty_metrics" in result_dict

        # 验证指标字段结构
        base_metrics = result_dict["base_metrics"]
        assert "total_return" in base_metrics
        assert "sharpe_ratio" in base_metrics
        assert "win_rate" in base_metrics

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
        expected_types = {"ssot_evaluator", "backtest_engine", "autogen_evaluator"}
        actual_types = {e.value for e in EvaluatorType}

        assert actual_types == expected_types

    def test_evaluation_mode_consistency(self):
        """测试评估模式一致性"""
        # 验证所有评估模式都有对应的字符串值
        expected_modes = {"training", "validation", "testing", "production"}
        actual_modes = {m.value for m in EvaluationMode}

        assert actual_modes == expected_modes

    def test_metrics_field_consistency(self):
        """测试指标字段一致性"""
        # 创建完整的评估结果
        result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        result_dict = result.to_dict()

        # 验证所有指标字段都在字典中
        required_metric_sections = ["base_metrics", "contextual_metrics", "novelty_metrics"]
        for section in required_metric_sections:
            assert section in result_dict
            assert isinstance(result_dict[section], dict)

        # 验证基础指标字段完整性
        base_fields = [
            "total_return",
            "annual_return",
            "max_drawdown",
            "volatility",
            "sharpe_ratio",
            "calmar_ratio",
            "win_rate",
            "profit_factor",
            "total_trades",
            "winning_trades",
            "losing_trades",
        ]

        for field in base_fields:
            assert field in result_dict["base_metrics"]
