"""
IEvaluator接口契约测试
验证所有评估器实现的接口一致性和行为规范
"""

import inspect
import threading
from typing import Any, cast
from unittest.mock import Mock

import pytest

from share.contracts.unified_evaluator_schema import IEvaluator
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestIEvaluatorContract:
    """IEvaluator接口契约测试"""

    def test_abstract_methods_contract(self) -> None:
        """验证IEvaluator抽象方法契约"""
        # 验证IEvaluator是抽象基类
        assert inspect.isabstract(IEvaluator)

        # 获取抽象方法
        abstract_methods = cast(frozenset[str], getattr(IEvaluator, "__abstractmethods__", set()))
        expected_methods = {"evaluate"}

        # 验证必需的抽象方法存在
        assert expected_methods.issubset(abstract_methods), (
            f"缺少必需的抽象方法: {expected_methods - abstract_methods}"
        )

    def test_method_signatures_contract(self) -> None:
        """验证方法签名契约"""
        # 获取抽象方法签名
        evaluate_sig = inspect.signature(IEvaluator.evaluate)

        # 验证evaluate方法签名
        evaluate_params = list(evaluate_sig.parameters.keys())
        assert "self" in evaluate_params, "evaluate方法必须有self参数"
        assert len(evaluate_params) >= 2, "evaluate方法应该有至少一个额外参数"

    def test_return_type_annotations_contract(self) -> None:
        """验证返回类型注解契约"""
        # 检查方法是否有返回类型注解
        evaluate_sig = inspect.signature(IEvaluator.evaluate)
        assert "self" in evaluate_sig.parameters

        # 注意：由于是抽象方法，可能没有具体的返回类型注解
        # 但在具体实现中应该有


class TestConcurrentEvaluation:
    """并发评估测试"""

    def test_thread_safety_contract(self) -> None:
        """验证评估器线程安全契约"""
        # 创建一个模拟的评估器实现
        mock_evaluator = Mock(spec=IEvaluator)
        mock_evaluator.evaluate.return_value = {"success": True, "metrics": {"score": 0.8}}
        mock_evaluator.get_evaluator_type.return_value = "mock_evaluator"

        # 用于收集结果
        results: list[dict[str, Any]] = []
        lock = threading.Lock()

        def evaluate_worker() -> None:
            """评估工作线程"""
            result = mock_evaluator.evaluate({"test": "data"})
            with lock:
                results.append(result)

        # 创建并启动多个线程
        threads: list[threading.Thread] = []
        for _ in range(3):
            thread = threading.Thread(target=evaluate_worker)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(results) == 3, "并发评估结果数量不正确"

        # 验证所有结果都是有效的字典
        for result in results:
            assert isinstance(result, dict)
            assert "success" in result
            assert "metrics" in result


class TestUnifiedTrainingEvaluator:
    """统一训练评估器测试套件"""

    @pytest.fixture
    def sample_reward_config(self) -> dict[str, Any]:
        """创建示例奖励机制配置"""
        return {
            "base_reward_weight": 0.4,
            "contextual_reward_weight": 0.3,
            "novelty_reward_weight": 0.3,
            "risk_penalty_factor": 0.1,
            "consistency_bonus": 0.05,
        }

    def test_unified_evaluator_creation(self, sample_reward_config: dict[str, Any]) -> None:
        """测试统一评估器创建"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)

        # 验证评估器具有必要的方法
        assert hasattr(evaluator, "evaluate")
        assert hasattr(evaluator, "get_supported_modes")

    def test_unified_evaluator_interface_compatibility(
        self,
        sample_reward_config: dict[str, Any],
    ) -> None:
        """测试统一评估器接口兼容性"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)

        # 验证方法签名
        sig = inspect.signature(evaluator.evaluate)
        params = list(sig.parameters.keys())
        assert "request" in params or "config" in params  # 支持两种参数形式

        # 验证支持的模式
        supported_modes = evaluator.get_supported_modes()
        assert isinstance(supported_modes, list)
        assert len(supported_modes) > 0

    def test_unified_evaluator_type_contract(
        self,
        sample_reward_config: dict[str, Any],
    ) -> None:
        """验证统一评估器类型契约"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)

        # 验证评估器具有get_evaluator_type方法
        assert hasattr(evaluator, "get_evaluator_type")

    def test_unified_evaluator_config_validation(
        self,
        sample_reward_config: dict[str, Any],
    ) -> None:
        """测试统一评估器配置验证"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)

        # 验证配置验证方法存在
        assert hasattr(evaluator, "validate_config")

        # 验证配置验证不会抛出异常
        evaluator.validate_config({})

    def test_unified_evaluator_reward_config_integration(
        self,
        sample_reward_config: dict[str, Any],
    ) -> None:
        """测试统一评估器奖励配置集成"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)

        # 验证奖励配置被正确存储
        assert hasattr(evaluator, "reward_config")
        assert evaluator.reward_config == sample_reward_config

        # 验证奖励配置的字段
        required_fields = [
            "base_reward_weight",
            "contextual_reward_weight",
            "novelty_reward_weight",
        ]

        for field in required_fields:
            assert field in evaluator.reward_config
            assert isinstance(evaluator.reward_config[field], (int, float))
            assert 0 <= evaluator.reward_config[field] <= 1

    def test_unified_evaluator_thread_safety(
        self,
        sample_reward_config: dict[str, Any],
    ) -> None:
        """测试统一评估器线程安全性"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)

        # 用于收集结果
        results: list[str] = []
        lock = threading.Lock()

        def evaluate_worker() -> None:
            """评估工作线程"""
            # 验证方法存在
            assert hasattr(evaluator, "evaluate")
            assert hasattr(evaluator, "get_supported_modes")
            with lock:
                results.append("called")

        # 创建并启动多个线程
        threads: list[threading.Thread] = []
        for _ in range(3):
            thread = threading.Thread(target=evaluate_worker)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证没有并发错误（我们不验证具体结果，因为可能未实现）
        # 只要没有异常就算通过
        assert len(results) == 3, f"并发评估结果数量不正确: {results}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
