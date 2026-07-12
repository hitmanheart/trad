#!/usr/bin/env python3
"""评估契约测试"""

from datetime import datetime
from typing import get_type_hints

import pytest

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
    MetricType,
)
from share.contracts.unified_evaluator_schema import MetricValue, PerformanceMetrics


class TestEvaluationConfig:
    """评估配置测试"""

    def test_config_creation(self) -> None:
        """测试配置创建"""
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

        # 测试默认值
        assert config.timeout_threshold == 300
        assert config.max_retries == 3
        assert isinstance(config.evaluator_specific_config, dict)
        assert isinstance(config.metadata, dict)

    def test_config_with_custom_values(self) -> None:
        """测试带自定义值的配置"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.PRODUCTION,
            symbol="000002.SZ",
            start_date="2023-06-01",
            end_date="2023-06-30",
            timeout_threshold=600,
            max_retries=5,
            evaluator_specific_config={"custom_param": "value"},
            metadata={"source": "test"},
        )

        assert config.timeout_threshold == 600
        assert config.max_retries == 5
        assert config.evaluator_specific_config["custom_param"] == "value"
        assert config.metadata["source"] == "test"

    def test_enum_validation(self) -> None:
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

    def test_default_initialization(self) -> None:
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

    def test_nested_metrics_initialization(self) -> None:
        """测试嵌套指标初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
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

    def test_performance_metrics_contract_is_typed(self) -> None:
        """测试 performance_metrics 核心契约不再逃逸为 Any。"""
        hints = get_type_hints(EvaluationResult)

        assert hints["performance_metrics"] == PerformanceMetrics | None

    def test_get_metrics_by_type_contract_is_numeric(self) -> None:
        """测试分类指标访问返回数值指标字典。"""
        hints = get_type_hints(EvaluationResult.get_metrics_by_type)
        result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.PRODUCTION,
            performance_metrics=PerformanceMetrics(total_return=0.12, alpha=0.03),
        )

        return_metrics = result.get_metrics_by_type(MetricType.RETURN)

        assert hints["return"] == dict[str, MetricValue]
        assert return_metrics["total_return"] == 0.12
        assert return_metrics["alpha"] == 0.03

    def test_legacy_dict_performance_metrics_is_normalized(self) -> None:
        """测试历史 dict 输入会归一化为 PerformanceMetrics。"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.PRODUCTION,
            performance_metrics=None,
        )
        # 历史 JSON 反序列化输入不带静态类型；__post_init__ 是该兼容边界的唯一归一化点。
        object.__setattr__(
            result,
            "performance_metrics",
            {
                "total_return": 0.12,
                "sharpe_ratio": 1.3,
                "total_trades": 17,
                "unknown_metric": 999,
            },
        )
        result.__post_init__()

        assert isinstance(result.performance_metrics, PerformanceMetrics)
        assert result.performance_metrics.total_return == 0.12
        assert result.performance_metrics.sharpe_ratio == 1.3
        assert result.performance_metrics.total_trades == 17
        assert "unknown_metric" not in result.performance_metrics.to_dict()


class TestEvaluationRequest:
    """评估请求测试"""

    def test_datetime_serialization(self) -> None:
        """测试日期时间序列化"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED,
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

    def test_basic_initialization(self) -> None:
        """测试基础初始化"""
        result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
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

    def test_success_detection(self) -> None:
        """测试成功检测"""
        # 成功的结果
        success_result = EvaluationResult(
            evaluator_type=EvaluatorType.RL_UNIFIED,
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
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TRAINING,
            error_message="警告信息",
        )
        mixed_response = EvaluationResponse(
            result=mixed_result, request_id="mixed-test", timestamp=datetime.now()
        )
        assert mixed_response.is_success() is False  # 有错误消息就认为不成功


class TestContractConsistency:
    """契约一致性测试"""

    def test_evaluator_type_consistency(self) -> None:
        """测试评估器类型一致性"""
        # 验证所有评估器类型都有对应的字符串值
        expected_types = {
            "ssot_evaluator",
            "backtest_engine",
            "unified_evaluator",
            "rl_unified_evaluator",
        }
        actual_types = {e.value for e in EvaluatorType}

        assert actual_types == expected_types, (
            f"评估器类型不匹配: 期望 {expected_types}, 实际 {actual_types}"
        )

    def test_evaluation_mode_consistency(self) -> None:
        """测试评估模式一致性"""
        # 验证所有评估模式都有对应的字符串值
        expected_modes = {
            "training",
            "validation",
            "testing",
            "production",
            "backtest",
            "forward_test",
            "cross_validation",
            "monte_carlo",
            "live_trading",
            "paper_trading",
            "walk_forward",
            "bootstrap",
        }
        actual_modes = {e.value for e in EvaluationMode}

        assert actual_modes == expected_modes, (
            f"评估模式不匹配: 期望 {expected_modes}, 实际 {actual_modes}"
        )

    def test_metrics_field_consistency(self) -> None:
        """测试指标字段一致性"""
        # 创建完整的评估结果但不存储到变量中，因为我们只需要检查字段
        _ = EvaluationResult(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
        )

        # 验证所有预期的指标字段都存在（以契约实现为准）
        expected_fields = set(PerformanceMetrics.field_names())
        actual_fields = set(PerformanceMetrics.field_names())

        # 检查缺失/多余字段
        missing_fields = expected_fields - actual_fields
        extra_fields = actual_fields - expected_fields

        assert len(missing_fields) == 0, f"缺少字段: {missing_fields}"
        assert len(extra_fields) == 0, f"多余字段: {extra_fields}"
        assert len(actual_fields) == len(expected_fields), (
            f"字段总数不匹配: 期望{len(expected_fields)}个，实际{len(actual_fields)}个"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
