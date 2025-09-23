"""
统一指标Schema契约测试

验证evaluation_metrics模块的数据类定义、工具函数和接口契约。
确保与现有系统的兼容性和正确性。
"""

from datetime import datetime

import numpy as np

from contracts.evaluation_metrics import (
    EvaluationResult,
    PerformanceMetrics,
    calculate_calmar_ratio,
    calculate_information_ratio,
    calculate_max_drawdown,
    calculate_profit_loss_ratio,
    calculate_sharpe_ratio,
    calculate_sortino_ratio,
    calculate_win_rate,
    create_performance_metrics_from_returns,
    normalize_performance_metrics,
)


class TestPerformanceMetrics:
    """PerformanceMetrics数据类契约测试"""

    def test_default_initialization(self):
        """测试默认初始化"""
        metrics = PerformanceMetrics()

        # 验证所有数值字段默认为0
        assert metrics.total_return == 0.0
        assert metrics.annualized_return == 0.0
        assert metrics.volatility == 0.0
        assert metrics.max_drawdown == 0.0
        assert metrics.sharpe_ratio == 0.0
        assert metrics.win_rate == 0.0
        assert metrics.total_trades == 0

        # 验证可选字段默认为None
        assert metrics.calculation_date is None
        assert metrics.period_start is None
        assert metrics.period_end is None

    def test_field_types(self):
        """测试字段类型契约"""
        now = datetime.now()
        metrics = PerformanceMetrics(
            total_return=0.15,
            volatility=0.12,
            sharpe_ratio=1.25,
            total_trades=100,
            calculation_date=now,
        )

        # 验证数值类型
        assert isinstance(metrics.total_return, float)
        assert isinstance(metrics.volatility, float)
        assert isinstance(metrics.sharpe_ratio, float)
        assert isinstance(metrics.total_trades, int)
        assert isinstance(metrics.calculation_date, datetime)

    def test_to_dict_conversion(self):
        """测试字典转换契约"""
        now = datetime.now()
        metrics = PerformanceMetrics(
            total_return=0.15, sharpe_ratio=1.25, total_trades=100, calculation_date=now
        )

        result = metrics.to_dict()

        # 验证字典结构
        assert isinstance(result, dict)
        assert result["total_return"] == 0.15
        assert result["sharpe_ratio"] == 1.25
        assert result["total_trades"] == 100
        assert result["calculation_date"] == now.isoformat()

    def test_from_dict_creation(self):
        """测试从字典创建契约"""
        now = datetime.now()
        data = {
            "total_return": 0.15,
            "sharpe_ratio": 1.25,
            "total_trades": 100,
            "calculation_date": now.isoformat(),
            "extra_field": "should_be_ignored",  # 额外字段应被忽略
        }

        metrics = PerformanceMetrics.from_dict(data)

        assert metrics.total_return == 0.15
        assert metrics.sharpe_ratio == 1.25
        assert metrics.total_trades == 100
        assert metrics.calculation_date == now
        assert not hasattr(metrics, "extra_field")

    def test_serialization_roundtrip(self):
        """测试序列化往返契约"""
        now = datetime.now()
        original = PerformanceMetrics(
            total_return=0.15,
            annualized_return=0.12,
            volatility=0.18,
            sharpe_ratio=0.67,
            max_drawdown=0.08,
            win_rate=0.55,
            total_trades=150,
            calculation_date=now,
        )

        # 序列化后反序列化
        data = original.to_dict()
        restored = PerformanceMetrics.from_dict(data)

        # 验证所有字段保持一致
        assert restored.total_return == original.total_return
        assert restored.annualized_return == original.annualized_return
        assert restored.volatility == original.volatility
        assert restored.sharpe_ratio == original.sharpe_ratio
        assert restored.max_drawdown == original.max_drawdown
        assert restored.win_rate == original.win_rate
        assert restored.total_trades == original.total_trades
        assert restored.calculation_date == original.calculation_date


class TestEvaluationResult:
    """EvaluationResult数据类契约测试"""

    def test_initialization_with_metrics(self):
        """测试使用性能指标初始化"""
        metrics = PerformanceMetrics(total_return=0.15, sharpe_ratio=1.25)
        result = EvaluationResult(
            performance_metrics=metrics, evaluator_type="backtest", strategy_id="test_strategy"
        )

        assert result.performance_metrics == metrics
        assert result.evaluator_type == "backtest"
        assert result.strategy_id == "test_strategy"
        assert result.is_valid is True
        assert len(result.warnings) == 0
        assert len(result.errors) == 0

    def test_warning_and_error_handling(self):
        """测试警告和错误处理契约"""
        metrics = PerformanceMetrics()
        result = EvaluationResult(performance_metrics=metrics)

        # 添加警告不应影响有效性
        result.add_warning("Low sample size")
        assert result.is_valid is True
        assert len(result.warnings) == 1
        assert "Low sample size" in result.warnings

        # 添加错误应标记为无效
        result.add_error("Calculation failed")
        assert result.is_valid is False
        assert len(result.errors) == 1
        assert "Calculation failed" in result.errors

    def test_to_dict_with_numpy_arrays(self):
        """测试包含numpy数组的字典转换"""
        metrics = PerformanceMetrics(total_return=0.15)
        returns = np.array([0.01, 0.02, -0.01, 0.03])
        benchmark = np.array([0.005, 0.015, -0.005, 0.025])

        result = EvaluationResult(
            performance_metrics=metrics, raw_returns=returns, benchmark_returns=benchmark
        )

        data = result.to_dict()

        # 验证numpy数组转换为列表
        assert isinstance(data["raw_returns"], list)
        assert isinstance(data["benchmark_returns"], list)
        assert data["raw_returns"] == returns.tolist()
        assert data["benchmark_returns"] == benchmark.tolist()


class TestMetricsCalculationFunctions:
    """指标计算函数契约测试"""

    def test_sharpe_ratio_calculation(self):
        """测试夏普比率计算契约"""
        # 正常情况
        returns = np.array([0.01, 0.02, -0.01, 0.03, 0.005])
        sharpe = calculate_sharpe_ratio(returns, risk_free_rate=0.0)
        assert isinstance(sharpe, float)
        assert not np.isnan(sharpe)

        # 边界情况：空数组
        assert calculate_sharpe_ratio(np.array([])) == 0.0

        # 边界情况：零方差
        constant_returns = np.array([0.01, 0.01, 0.01, 0.01])
        assert calculate_sharpe_ratio(constant_returns) == 0.0

    def test_max_drawdown_calculation(self):
        """测试最大回撤计算契约"""
        # 正常情况：有回撤
        cumulative = np.array([1.0, 1.1, 1.05, 1.15, 1.08])
        max_dd = calculate_max_drawdown(cumulative)
        assert isinstance(max_dd, float)
        assert max_dd >= 0.0
        assert max_dd <= 1.0

        # 边界情况：空数组
        assert calculate_max_drawdown(np.array([])) == 0.0

        # 边界情况：单调递增
        increasing = np.array([1.0, 1.1, 1.2, 1.3])
        assert calculate_max_drawdown(increasing) == 0.0

    def test_win_rate_calculation(self):
        """测试胜率计算契约"""
        # 正常情况
        returns = np.array([0.01, -0.02, 0.03, -0.01, 0.02])
        win_rate = calculate_win_rate(returns)
        assert isinstance(win_rate, float)
        assert 0.0 <= win_rate <= 1.0
        assert win_rate == 0.6  # 3/5

        # 边界情况：全胜
        all_wins = np.array([0.01, 0.02, 0.03])
        assert calculate_win_rate(all_wins) == 1.0

        # 边界情况：全负
        all_losses = np.array([-0.01, -0.02, -0.03])
        assert calculate_win_rate(all_losses) == 0.0

        # 边界情况：空数组
        assert calculate_win_rate(np.array([])) == 0.0

    def test_profit_loss_ratio_calculation(self):
        """测试盈亏比计算契约"""
        # 正常情况
        returns = np.array([0.02, -0.01, 0.03, -0.015])
        pl_ratio = calculate_profit_loss_ratio(returns)
        assert isinstance(pl_ratio, float)
        assert pl_ratio > 0.0

        # 边界情况：只有盈利
        only_profits = np.array([0.01, 0.02, 0.03])
        assert calculate_profit_loss_ratio(only_profits) == 0.0

        # 边界情况：只有亏损
        only_losses = np.array([-0.01, -0.02, -0.03])
        assert calculate_profit_loss_ratio(only_losses) == 0.0

        # 边界情况：空数组
        assert calculate_profit_loss_ratio(np.array([])) == 0.0

    def test_information_ratio_calculation(self):
        """测试信息比率计算契约"""
        # 正常情况
        strategy_returns = np.array([0.01, 0.02, -0.01, 0.03])
        benchmark_returns = np.array([0.005, 0.015, -0.005, 0.025])

        info_ratio = calculate_information_ratio(strategy_returns, benchmark_returns)
        assert isinstance(info_ratio, float)
        assert not np.isnan(info_ratio)

        # 边界情况：长度不匹配（应自动截取）
        longer_benchmark = np.array([0.005, 0.015, -0.005, 0.025, 0.01, 0.02])
        info_ratio2 = calculate_information_ratio(strategy_returns, longer_benchmark)
        assert isinstance(info_ratio2, float)

        # 边界情况：空数组
        assert calculate_information_ratio(np.array([]), benchmark_returns) == 0.0
        assert calculate_information_ratio(strategy_returns, np.array([])) == 0.0


class TestNormalizationFunction:
    """标准化函数契约测试"""

    def test_z_score_normalization(self):
        """测试Z-score标准化契约"""
        original = PerformanceMetrics(total_return=0.15, sharpe_ratio=1.25, volatility=0.18)

        normalized = normalize_performance_metrics(original, method="z_score")

        # 验证原始对象未被修改
        assert original.total_return == 0.15
        assert original.sharpe_ratio == 1.25

        # 验证标准化结果
        assert isinstance(normalized, PerformanceMetrics)
        assert normalized.total_return != original.total_return
        assert normalized.sharpe_ratio != original.sharpe_ratio

    def test_min_max_normalization(self):
        """测试Min-Max标准化契约"""
        original = PerformanceMetrics(total_return=0.15, sharpe_ratio=1.25, win_rate=0.65)

        normalized = normalize_performance_metrics(original, method="min_max")

        # 验证标准化到[0,1]区间
        assert isinstance(normalized, PerformanceMetrics)
        assert 0.0 <= normalized.total_return <= 1.0
        assert 0.0 <= normalized.win_rate <= 1.0


class TestPerformanceMetricsFactory:
    """性能指标工厂函数契约测试"""

    def test_create_from_returns_basic(self):
        """测试从收益率创建基础契约"""
        returns = np.array([0.01, 0.02, -0.01, 0.03, -0.005, 0.015])

        metrics = create_performance_metrics_from_returns(returns)

        # 验证返回类型
        assert isinstance(metrics, PerformanceMetrics)

        # 验证基础指标计算
        assert metrics.total_return != 0.0
        assert metrics.annualized_return != 0.0
        assert metrics.volatility > 0.0
        assert metrics.sharpe_ratio != 0.0
        assert 0.0 <= metrics.win_rate <= 1.0
        assert metrics.total_trades == len(returns)

        # 验证元数据
        assert metrics.calculation_date is not None
        assert isinstance(metrics.calculation_date, datetime)

    def test_create_from_returns_with_benchmark(self):
        """测试包含基准的创建契约"""
        returns = np.array([0.01, 0.02, -0.01, 0.03])
        benchmark = np.array([0.005, 0.015, -0.005, 0.025])

        metrics = create_performance_metrics_from_returns(
            returns, benchmark_returns=benchmark, risk_free_rate=0.02
        )

        # 验证基准相关指标被计算
        assert metrics.information_ratio != 0.0
        assert metrics.alpha != 0.0
        assert metrics.beta != 1.0  # 应该不等于默认值
        assert metrics.tracking_error >= 0.0

    def test_create_from_empty_returns(self):
        """测试空收益率序列的边界情况"""
        metrics = create_performance_metrics_from_returns(np.array([]))

        # 验证返回默认值
        assert isinstance(metrics, PerformanceMetrics)
        assert metrics.total_return == 0.0
        assert metrics.volatility == 0.0
        assert metrics.sharpe_ratio == 0.0
        assert metrics.total_trades == 0


class TestContractCompatibility:
    """与现有契约的兼容性测试"""

    def test_field_compatibility_with_base_performance_metrics(self):
        """测试与BasePerformanceMetrics的字段兼容性"""
        # 验证关键字段存在且类型正确
        metrics = PerformanceMetrics()

        # 核心字段契约
        required_fields = [
            "total_return",
            "annualized_return",
            "volatility",
            "max_drawdown",
            "sharpe_ratio",
            "win_rate",
            "total_trades",
        ]

        for field in required_fields:
            assert hasattr(metrics, field), f"Missing required field: {field}"
            value = getattr(metrics, field)
            assert isinstance(value, int | float), f"Field {field} should be numeric"

    def test_evaluation_result_interface_contract(self):
        """测试EvaluationResult接口契约"""
        metrics = PerformanceMetrics(total_return=0.15)
        result = EvaluationResult(performance_metrics=metrics)

        # 验证必需方法存在
        assert hasattr(result, "add_warning")
        assert hasattr(result, "add_error")
        assert hasattr(result, "to_dict")

        # 验证方法签名契约
        result.add_warning("test")  # 应该接受字符串参数
        result.add_error("test")  # 应该接受字符串参数
        data = result.to_dict()  # 应该返回字典
        assert isinstance(data, dict)

    def test_calculation_function_signatures(self):
        """测试计算函数签名契约"""
        # 验证所有计算函数都接受numpy数组并返回float
        test_returns = np.array([0.01, 0.02, -0.01])

        functions_to_test = [
            calculate_sharpe_ratio,
            calculate_max_drawdown,
            calculate_sortino_ratio,
            calculate_calmar_ratio,
            calculate_win_rate,
            calculate_profit_loss_ratio,
        ]

        for func in functions_to_test:
            result = func(test_returns)
            assert isinstance(result, float | int), f"{func.__name__} should return numeric value"
            assert not np.isnan(result), f"{func.__name__} should not return NaN for valid input"


# 集成测试
class TestIntegrationScenarios:
    """集成场景测试"""

    def test_complete_evaluation_workflow(self):
        """测试完整评估工作流"""
        # 模拟真实的收益率数据
        np.random.seed(42)  # 固定随机种子
        returns = np.random.normal(0.001, 0.02, 252)  # 一年的日收益率
        benchmark_returns = np.random.normal(0.0008, 0.015, 252)

        # 创建性能指标
        metrics = create_performance_metrics_from_returns(
            returns, benchmark_returns=benchmark_returns, risk_free_rate=0.02
        )

        # 创建评估结果
        result = EvaluationResult(
            performance_metrics=metrics,
            evaluator_type="backtest",
            evaluation_mode="full",
            strategy_id="integration_test_strategy",
            raw_returns=returns,
            benchmark_returns=benchmark_returns,
        )

        # 验证完整工作流
        assert result.is_valid
        assert result.performance_metrics.total_trades == 252
        assert result.performance_metrics.calculation_date is not None

        # 验证序列化
        data = result.to_dict()
        assert "performance_metrics" in data
        assert "raw_returns" in data
        assert len(data["raw_returns"]) == 252

        # 验证标准化
        normalized_metrics = normalize_performance_metrics(metrics, method="min_max")
        assert isinstance(normalized_metrics, PerformanceMetrics)

    def test_error_handling_integration(self):
        """测试错误处理集成"""
        # 创建有问题的数据
        problematic_returns = np.array([np.nan, np.inf, -np.inf, 0.01])

        # 应该能够处理而不崩溃
        metrics = create_performance_metrics_from_returns(problematic_returns)
        result = EvaluationResult(performance_metrics=metrics)

        # 可以添加相应的警告
        result.add_warning("Contains invalid values")

        assert len(result.warnings) > 0
        assert result.is_valid  # 除非明确添加错误，否则仍然有效
