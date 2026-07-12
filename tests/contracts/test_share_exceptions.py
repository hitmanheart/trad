"""Share层异常模块契约测试
验证异常类型和错误响应构建器的接口一致性，确保迁移后的异常处理机制符合预期。
"""

import pytest

from share.exceptions import (
    BaseError,
    DataError,
    ErrorCategory,
    ErrorResponse,
    ErrorResponseBuilder,
    ErrorSeverity,
    ServiceError,
    StrategyError,
    StrategyExecutionError,
    StrategyLoadError,
    StrategyRegistrationError,
    TradingSystemError,
    convert_exception,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


class TestExceptionTypesContract:
    """异常类型契约测试"""

    def test_base_error_interface(self) -> None:
        """测试BaseError基础接口"""
        error = BaseError("测试错误")

        # 基础属性
        assert hasattr(error, "message")
        assert hasattr(error, "error_code")
        assert hasattr(error, "context")
        assert hasattr(error, "timestamp")

        # 基础方法
        assert hasattr(error, "to_dict")
        assert callable(error.to_dict)

        # 验证to_dict返回结构
        error_dict = error.to_dict()
        assert isinstance(error_dict, dict)
        assert "message" in error_dict
        assert "error_code" in error_dict
        assert "context" in error_dict
        assert "timestamp" in error_dict

    def test_data_error_inheritance(self) -> None:
        """测试DataError继承关系"""
        error = DataError("数据错误测试")

        # 继承关系
        assert isinstance(error, BaseError)
        assert isinstance(error, Exception)

        # 字符串表示
        assert "数据错误测试" in str(error)

    def test_service_error_inheritance(self) -> None:
        """测试ServiceError继承关系"""
        error = ServiceError("服务错误测试", service_name="test_service")

        # 继承关系
        assert isinstance(error, BaseError)
        assert isinstance(error, Exception)

        # 字符串表示
        assert "服务错误测试" in str(error)

        # 上下文信息
        error_dict = error.to_dict()
        context = _require_object(error_dict["context"])
        assert context["service_name"] == "test_service"

    def test_exception_with_context(self) -> None:
        """测试异常上下文信息"""
        context = {"key": "value", "number": 123}
        error = BaseError("测试错误", context=context)

        error_dict = error.to_dict()
        context = _require_object(error_dict["context"])
        assert context["key"] == "value"
        assert context["number"] == 123

    def test_strategy_error_hierarchy(self) -> None:
        """测试策略异常层次结构"""
        # 基础策略错误
        base_error = StrategyError("策略错误", strategy_name="test_strategy")
        assert isinstance(base_error, BaseError)

        # 策略执行错误
        exec_error = StrategyExecutionError("执行失败", strategy_name="test_strategy")
        assert isinstance(exec_error, StrategyError)
        assert isinstance(exec_error, BaseError)

        # 策略加载错误
        load_error = StrategyLoadError("加载失败", strategy_name="test_strategy")
        assert isinstance(load_error, StrategyError)
        assert isinstance(load_error, BaseError)

        # 策略注册错误
        reg_error = StrategyRegistrationError("注册失败", strategy_name="test_strategy")
        assert isinstance(reg_error, StrategyError)
        assert isinstance(reg_error, BaseError)


class TestErrorResponseContract:
    """错误响应契约测试"""

    def test_error_response_structure(self) -> None:
        """测试ErrorResponse结构"""
        response = ErrorResponse(
            error_code="TEST_001",
            message="测试错误",
            category=ErrorCategory.SYSTEM,
        )

        # 基础属性
        assert hasattr(response, "error_code")
        assert hasattr(response, "message")
        assert hasattr(response, "category")
        assert hasattr(response, "details")
        assert hasattr(response, "trace_id")
        assert hasattr(response, "timestamp")

        # 方法
        assert hasattr(response, "to_dict")
        assert callable(response.to_dict)

    def test_error_response_serialization(self) -> None:
        """测试ErrorResponse序列化"""
        response = ErrorResponse(
            error_code="TEST_001",
            message="测试错误",
            category=ErrorCategory.SYSTEM,
            details={"key": "value"},
        )

        response_dict = response.to_dict()

        # 验证结构
        assert isinstance(response_dict, dict)
        assert "error" in response_dict

        # 验证错误信息结构
        error_info = _require_object(response_dict["error"])
        assert "code" in error_info
        assert "message" in error_info
        assert "category" in error_info
        assert "details" in error_info
        assert "trace_id" in error_info
        assert "timestamp" in error_info


class TestErrorResponseBuilderContract:
    """错误响应构建器契约测试"""

    def test_builder_basic_methods(self) -> None:
        """测试构建器基础方法"""
        # 系统错误
        assert hasattr(ErrorResponseBuilder, "system_error")
        assert callable(ErrorResponseBuilder.system_error)

        # 业务错误
        assert hasattr(ErrorResponseBuilder, "business_error")
        assert callable(ErrorResponseBuilder.business_error)

        # 验证错误
        assert hasattr(ErrorResponseBuilder, "validation_error")
        assert callable(ErrorResponseBuilder.validation_error)

        # 从异常构建
        assert hasattr(ErrorResponseBuilder, "from_exception")
        assert callable(ErrorResponseBuilder.from_exception)

    def test_builder_system_error(self) -> None:
        """测试系统错误构建"""
        response = ErrorResponseBuilder.system_error(
            error_code="SYS_TEST_001", message="系统测试错误"
        )

        assert isinstance(response, ErrorResponse)
        assert response.error_code == "SYS_TEST_001"
        assert response.message == "系统测试错误"
        assert response.category == ErrorCategory.SYSTEM

    def test_builder_business_error(self) -> None:
        """测试业务错误构建"""
        response = ErrorResponseBuilder.business_error(
            error_code="BIZ_TEST_001", message="业务测试错误"
        )

        assert isinstance(response, ErrorResponse)
        assert response.error_code == "BIZ_TEST_001"
        assert response.message == "业务测试错误"
        assert response.category == ErrorCategory.BUSINESS


class TestConvertExceptionContract:
    """异常转换契约测试"""

    def test_convert_data_error(self) -> None:
        """测试数据错误转换"""
        original_error = DataError("数据处理失败")
        converted = convert_exception(original_error)

        # 应该转换为TradingSystemError
        assert isinstance(converted, TradingSystemError)
        assert id(converted) != id(original_error)
        assert "数据处理失败" in str(converted)

    def test_convert_service_error(self) -> None:
        """测试服务错误转换"""
        original_error = ServiceError("服务调用失败", service_name="test_service")
        converted = convert_exception(original_error)

        # 应该转换为TradingSystemError
        assert isinstance(converted, TradingSystemError)
        assert id(converted) != id(original_error)
        assert "服务调用失败" in str(converted)

    def test_convert_generic_exception(self) -> None:
        """测试通用异常转换"""
        original_error = ValueError("无效参数")
        converted = convert_exception(original_error, error_code="CONVERT_TEST")

        assert isinstance(converted, TradingSystemError)
        assert converted.error_code == "CONVERT_TEST"
        assert "ValueError" in converted.message


class TestErrorTypesContract:
    """错误类型契约测试"""

    def test_error_category_enum(self) -> None:
        """测试错误分类枚举"""
        # 验证关键分类存在
        assert hasattr(ErrorCategory, "SYSTEM")
        assert hasattr(ErrorCategory, "BUSINESS")
        assert hasattr(ErrorCategory, "VALIDATION")

        # 验证枚举值
        assert ErrorCategory.SYSTEM.value == "SYSTEM"
        assert ErrorCategory.BUSINESS.value == "BUSINESS"
        assert ErrorCategory.VALIDATION.value == "VALIDATION"

    def test_error_severity_enum(self) -> None:
        """测试错误严重性枚举"""
        # 验证关键严重性存在
        assert hasattr(ErrorSeverity, "LOW")
        assert hasattr(ErrorSeverity, "MEDIUM")
        assert hasattr(ErrorSeverity, "HIGH")
        assert hasattr(ErrorSeverity, "CRITICAL")

    def test_error_mapping_functions(self) -> None:
        """测试错误映射函数"""
        # 分类映射
        from share.types.error_types import ERROR_CATEGORY_MAPPING

        assert isinstance(ERROR_CATEGORY_MAPPING, dict)

        # 严重性映射
        from share.types.error_types import ERROR_SEVERITY_MAPPING

        assert isinstance(ERROR_SEVERITY_MAPPING, dict)


class TestBackwardCompatibility:
    """向后兼容性测试"""

    def test_interface_stability(self) -> None:
        """测试接口稳定性"""
        # 关键异常类型必须存在
        required_exceptions = [
            "BaseError",
            "TradingSystemError",
            "DataError",
            "ServiceError",
            "ValidationError",
            "ConfigurationError",
            "TimeoutError",
            "StrategyError",
            "StrategyExecutionError",
        ]

        from share import exceptions

        for exc_name in required_exceptions:
            assert hasattr(exceptions, exc_name), f"Missing exception: {exc_name}"

        # 关键工具类必须存在
        required_classes = [
            "ErrorResponse",
            "ErrorResponseBuilder",
            "ErrorCode",
            "ErrorCategory",
            "ErrorSeverity",
        ]

        for class_name in required_classes:
            assert hasattr(exceptions, class_name), f"Missing class: {class_name}"

        # 关键函数必须存在
        required_functions = [
            "get_error_category",
            "get_error_severity",
            "convert_exception",
        ]

        for func_name in required_functions:
            assert hasattr(exceptions, func_name), f"Missing function: {func_name}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
