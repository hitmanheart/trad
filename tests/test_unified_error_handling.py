"""统一错误处理框架集成测试

测试新的错误响应格式、trace_id传递机制和异常处理器的集成功能。
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# 导入必须在sys.path.insert之后立即进行
from core.error_response import (  # noqa: E402
    ErrorCategory,
    ErrorCode,
    ErrorResponse,
    ErrorResponseBuilder,
    create_error_response,
    create_system_error,
    create_validation_error,
)
from core.exception_handlers import (  # noqa: E402
    BaseExceptionHandler,
    ExceptionContext,
    ExceptionHandlingStrategy,
)
from core.exceptions import ConfigError, DataError  # noqa: E402
from core.trace_context import (  # noqa: E402
    TraceableOperation,
    TraceContext,
    ensure_trace_id,
    propagate_trace_id,
    trace_context,
    with_trace,
)


class TestErrorResponse:
    """错误响应格式测试"""

    def test_error_code_creation(self):
        """测试错误码创建"""
        code = ErrorCode.DATA_FETCH_FAILED
        assert code.category == ErrorCategory.SYSTEM
        assert code.code == "DATA_001"
        assert "数据获取失败" in code.message

    def test_error_response_creation(self):
        """测试错误响应创建"""
        response = ErrorResponse(
            error_code="DATA_001",
            message="测试错误",
            category=ErrorCategory.SYSTEM,
            trace_id="test-trace-123",
        )

        assert not response.success
        assert response.error_code == "DATA_001"
        assert response.message == "测试错误"
        assert response.trace_id == "test-trace-123"
        assert response.timestamp is not None

    def test_error_response_builder(self):
        """测试错误响应构建器"""
        # 测试系统错误构建器
        response1 = ErrorResponseBuilder.system_error(
            error_code="CUSTOM_001",
            message="自定义系统错误",
            details={"field": "value"},
            trace_id="custom-trace",
        )

        assert response1.error_code == "CUSTOM_001"
        assert response1.message == "自定义系统错误"
        assert response1.trace_id == "custom-trace"
        assert response1.details == {"field": "value"}

        # 测试验证错误构建器
        response2 = ErrorResponseBuilder.validation_error(message="参数验证失败")
        assert response2.category == ErrorCategory.VALIDATION

    def test_convenience_functions(self):
        """测试便捷函数"""
        # 测试通用错误响应
        response1 = create_error_response(
            ErrorCode.SYSTEM_INTERNAL_ERROR.code, "系统内部错误", trace_id="trace-1"
        )
        assert response1.error_code == ErrorCode.SYSTEM_INTERNAL_ERROR.code

        # 测试验证错误
        response2 = create_validation_error("参数无效", details={"param": "invalid_value"})
        assert response2.error_code == ErrorCode.VALIDATION_INVALID_PARAM.code
        assert response2.details["param"] == "invalid_value"

        # 测试系统错误
        response3 = create_system_error("内部错误")
        assert response3.error_code == ErrorCode.SYSTEM_INTERNAL_ERROR.code


class TestTraceContext:
    """Trace上下文测试"""

    def setup_method(self):
        """每个测试前清理trace上下文"""
        TraceContext.clear()

    def test_trace_context_basic(self):
        """测试基本trace上下文功能"""
        # 初始状态
        assert TraceContext.get_trace_id() is None

        # 设置trace_id
        trace_id = "test-trace-123"
        TraceContext.set_trace_id(trace_id)
        assert TraceContext.get_trace_id() == trace_id

        # 清理
        TraceContext.clear()
        assert TraceContext.get_trace_id() is None

    def test_trace_context_manager(self):
        """测试trace上下文管理器"""
        trace_id = "context-trace-456"

        with trace_context(trace_id):
            assert TraceContext.get_trace_id() == trace_id

            # 嵌套上下文
            nested_trace_id = "nested-trace-789"
            with trace_context(nested_trace_id):
                assert TraceContext.get_trace_id() == nested_trace_id

            # 恢复外层上下文
            assert TraceContext.get_trace_id() == trace_id

        # 上下文结束后清理
        assert TraceContext.get_trace_id() is None

    def test_with_trace_decorator(self):
        """测试with_trace装饰器"""

        @with_trace("decorator-trace")
        def test_function():
            return TraceContext.get_trace_id()

        result = test_function()
        assert result == "decorator-trace"

        # 函数执行后trace_id应该被清理
        assert TraceContext.get_trace_id() is None

    def test_ensure_trace_id_decorator(self):
        """测试ensure_trace_id装饰器"""

        @ensure_trace_id
        def test_function():
            return TraceContext.get_trace_id()

        # 没有现有trace_id时，应该生成新的
        result1 = test_function()
        assert result1 is not None
        assert len(result1) > 0

        # 有现有trace_id时，应该保持不变
        existing_trace = "existing-trace"
        with trace_context(existing_trace):
            result2 = test_function()
            assert result2 == existing_trace

    def test_traceable_operation(self):
        """测试TraceableOperation基类"""

        class TestOperation(TraceableOperation):
            def execute(self):
                return self.get_trace_id()

        operation = TestOperation()

        # 没有trace_id时执行
        result1 = operation.execute()
        assert result1 is not None

        # 有trace_id时执行
        with trace_context("operation-trace"):
            result2 = operation.execute()
            assert result2 == "operation-trace"

    def test_propagate_trace_id(self):
        """测试trace_id传播函数"""

        @propagate_trace_id
        def child_function():
            return TraceContext.get_trace_id()

        def parent_function():
            TraceContext.set_trace_id("parent-trace")
            return child_function()

        result = parent_function()
        assert result == "parent-trace"


class TestExceptionHandlerIntegration:
    """异常处理器集成测试"""

    def setup_method(self):
        """每个测试前清理trace上下文"""
        TraceContext.clear()

    def test_exception_handler_with_trace(self):
        """测试异常处理器与trace_id集成"""
        # 创建异常处理器，使用LOG_AND_CONTINUE策略以确保_log_exception被调用
        handler = BaseExceptionHandler(strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE)

        # 设置trace_id
        trace_id = "handler-trace-123"
        TraceContext.set_trace_id(trace_id)

        # 创建异常上下文
        context = ExceptionContext(operation="test_operation", module="test_module")

        # 测试异常处理
        test_exception = DataError("测试数据错误")

        with patch.object(handler, "_audit_exception") as mock_audit:
            with patch.object(handler, "_log_exception") as mock_log:
                # LOG_AND_CONTINUE策略不会抛出异常，而是返回fallback_value
                result = handler.handle(test_exception, context)

                # 验证审计和日志调用
                mock_audit.assert_called_once()
                mock_log.assert_called_once()

                # 验证返回值为None（默认fallback_value）
                assert result is None

                # 验证trace_id传递
                audit_call_args = mock_audit.call_args[0]
                assert len(audit_call_args) >= 2

    def test_create_error_response_integration(self):
        """测试创建错误响应的集成功能"""
        handler = BaseExceptionHandler()

        # 设置trace_id
        trace_id = "response-trace-456"
        TraceContext.set_trace_id(trace_id)

        # 创建异常
        exception = ConfigError("配置错误")

        # 创建异常上下文
        context = ExceptionContext(
            operation="test_operation",
            module="test_module",
            trace_id=trace_id,
            additional_context={"config_key": "invalid_value"},
        )

        # 创建错误响应
        response = handler.create_error_response(exception, context)

        # 验证响应格式
        assert isinstance(response, ErrorResponse)
        assert not response.success
        assert response.trace_id == trace_id
        assert "config_key" in response.details["context"]
        assert response.details["context"]["config_key"] == "invalid_value"
        assert "配置错误" in response.message


class TestEndToEndScenarios:
    """端到端场景测试"""

    def setup_method(self):
        """每个测试前清理trace上下文"""
        TraceContext.clear()

    def test_complete_error_handling_flow(self):
        """测试完整的错误处理流程"""
        # 模拟一个完整的操作流程

        @ensure_trace_id
        def data_operation():
            """模拟数据操作"""
            # 获取当前trace_id
            TraceContext.get_trace_id()

            # 模拟异常
            raise DataError("数据库连接失败")

        @propagate_trace_id
        def service_operation():
            """模拟服务操作"""
            try:
                return data_operation()
            except DataError as e:
                # 使用异常处理器处理
                handler = BaseExceptionHandler()
                context = ExceptionContext(
                    operation="service_operation",
                    module="test_service",
                    additional_context={"service": "data_service"},
                )

                # 创建错误响应
                response = handler.create_error_response(e, context)

                return response

        # 执行操作
        result = service_operation()

        # 验证结果
        assert isinstance(result, ErrorResponse)
        assert not result.success
        assert result.trace_id is not None
        assert "数据库连接失败" in result.message
        assert result.details["context"]["service"] == "data_service"

    def test_nested_operations_trace_propagation(self):
        """测试嵌套操作中的trace传播"""
        trace_ids = []

        @ensure_trace_id
        def level_3_operation():
            trace_ids.append(("level_3", TraceContext.get_trace_id()))
            return "level_3_result"

        @propagate_trace_id
        def level_2_operation():
            trace_ids.append(("level_2", TraceContext.get_trace_id()))
            return level_3_operation()

        @with_trace("root-trace")
        def level_1_operation():
            trace_ids.append(("level_1", TraceContext.get_trace_id()))
            return level_2_operation()

        # 执行嵌套操作
        result = level_1_operation()

        # 验证结果
        assert result == "level_3_result"

        # 验证trace_id传播
        assert len(trace_ids) == 3

        # 所有层级应该使用相同的trace_id
        root_trace_id = trace_ids[0][1]
        assert root_trace_id == "root-trace"

        for level, trace_id in trace_ids:
            assert trace_id == root_trace_id, f"Level {level} has different trace_id: {trace_id}"


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
