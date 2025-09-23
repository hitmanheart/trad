"""
IEvaluator统一接口契约

定义所有评估器必须遵循的标准接口，确保评估器间的互换性和一致性。
采用Protocol实现运行时类型检查，支持鸭子类型和严格类型验证。

设计原则：
1. 接口最小化：仅定义核心评估方法
2. 类型安全：使用Protocol确保编译时和运行时类型检查
3. 向后兼容：通过适配器模式支持现有评估器
4. 可扩展性：支持未来新增评估器类型
"""

from abc import ABC, abstractmethod
from typing import Any, Protocol, runtime_checkable

from .evaluation_contracts import (
    EvaluationConfig,
    EvaluationRequest,
    EvaluationResponse,
    EvaluatorType,
)


@runtime_checkable
class IEvaluator(Protocol):
    """
    统一评估器接口契约

    所有评估器（StrategyEvaluator、SSOTEvaluator、BacktestEngine等）
    必须实现此接口，确保评估逻辑的标准化和互换性。

    使用Protocol而非ABC，支持鸭子类型的同时提供运行时类型检查。
    """

    def evaluate(self, request: EvaluationRequest) -> EvaluationResponse:
        """
        执行策略评估

        Args:
            request: 标准化评估请求，包含策略实例、配置、市场数据等

        Returns:
            EvaluationResponse: 标准化评估响应，包含结果、处理时间、错误信息等

        Raises:
            ValueError: 当请求参数无效时
            RuntimeError: 当评估过程出现错误时
        """
        ...

    def get_evaluator_type(self) -> EvaluatorType:
        """
        获取评估器类型标识

        Returns:
            EvaluatorType: 评估器类型枚举值
        """
        ...

    def validate_config(self, config: EvaluationConfig) -> dict[str, Any]:
        """
        验证评估配置的有效性

        Args:
            config: 评估配置对象

        Returns:
            dict: 包含is_valid和errors字段的验证结果
        """
        ...

    def get_supported_modes(self) -> list[str]:
        """
        获取支持的评估模式列表

        Returns:
            list[str]: 支持的评估模式名称列表
        """
        ...


class BaseEvaluator(ABC):
    """
    评估器基类

    为具体评估器实现提供通用功能和默认行为。
    继承此类的评估器自动符合IEvaluator接口契约。
    """

    def __init__(self, evaluator_type: EvaluatorType):
        """
        初始化评估器基类

        Args:
            evaluator_type: 评估器类型
        """
        self._evaluator_type = evaluator_type
        self._supported_modes: list[str] = []

    def get_evaluator_type(self) -> EvaluatorType:
        """获取评估器类型"""
        return self._evaluator_type

    def get_supported_modes(self) -> list[str]:
        """获取支持的评估模式"""
        return self._supported_modes.copy()

    def validate_config(self, config: EvaluationConfig) -> dict[str, Any]:
        """
        默认配置验证实现

        子类可以重写此方法提供特定的验证逻辑

        Returns:
            dict: 包含is_valid和errors字段的验证结果
        """
        if not config:
            return {"is_valid": False, "errors": ["配置对象为空"]}

        errors = []

        # 基础验证：检查必需字段
        required_fields = ["initial_capital", "evaluation_mode"]
        for field in required_fields:
            if not hasattr(config, field) or getattr(config, field) is None:
                errors.append(f"缺少必需字段: {field}")

        return {"is_valid": len(errors) == 0, "errors": errors}

    @abstractmethod
    def evaluate(self, request: EvaluationRequest) -> EvaluationResponse:
        """子类必须实现的评估方法"""
        pass


def is_evaluator_compatible(obj: object) -> bool:
    """
    检查对象是否符合IEvaluator接口契约

    Args:
        obj: 待检查的对象

    Returns:
        bool: 是否符合接口契约
    """
    return isinstance(obj, IEvaluator)


def validate_evaluator_interface(evaluator: IEvaluator) -> tuple[bool, list[str]]:
    """
    验证评估器接口完整性

    Args:
        evaluator: 评估器实例

    Returns:
        tuple[bool, list[str]]: (是否有效, 错误信息列表)
    """
    errors = []

    # 检查必需方法
    required_methods = ["evaluate", "get_evaluator_type", "validate_config", "get_supported_modes"]
    for method_name in required_methods:
        if not hasattr(evaluator, method_name):
            errors.append(f"缺少必需方法: {method_name}")
        elif not callable(getattr(evaluator, method_name)):
            errors.append(f"方法不可调用: {method_name}")

    # 检查类型兼容性
    if not isinstance(evaluator, IEvaluator):
        errors.append("对象不符合IEvaluator接口契约")

    return len(errors) == 0, errors
