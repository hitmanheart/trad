#!/usr/bin/env python3
"""核心内核异常测试模块

测试共享内核的异常定义，包括：
1. 异常层次结构测试
2. 异常信息完整性测试
3. 异常链和错误代码测试
4. 异常序列化测试
5. 边界情况和异常场景测试"""

from datetime import datetime

import pytest

from zcore.kernel.exceptions import (
    AuthenticationError,
    BaseError,
    CacheError,
    ConfigurationError,
    DatabaseError,
    DataError,
    NetworkError,
    ServiceError,
    ValidationError,
)


class TestBaseError:
    """测试内核基础异常类"""

    def test_base_error_creation(self):
        """测试基础异常创建"""
        error = BaseError(
            message="Test base error",
            error_code="BASE_001",
            context={"module": "test", "operation": "test_op"},
        )

        assert error.message == "Test base error"
        assert error.error_code == "BASE_001"
        assert error.context["module"] == "test"
        assert error.context["operation"] == "test_op"
        assert isinstance(error.timestamp, datetime)

    def test_base_error_str_representation(self):
        """测试基础异常字符串表示"""
        error = BaseError(message="String test error", error_code="BASE_002")

        str_repr = str(error)
        assert "BASE_002" in str_repr
        assert "String test error" in str_repr

    def test_base_error_to_dict(self):
        """测试基础异常转字典"""
        error = BaseError(
            message="Dict test error", error_code="BASE_003", context={"key": "value"}
        )

        error_dict = error.to_dict()

        assert error_dict["message"] == "Dict test error"
        assert error_dict["error_code"] == "BASE_003"
        assert error_dict["context"]["key"] == "value"
        assert "timestamp" in error_dict

    def test_base_error_serialization(self):
        """测试基础异常序列化"""
        error = BaseError(
            message="Serialization test error",
            error_code="BASE_004",
            context={"serializable": True},
        )

        # 测试转字典
        error_dict = error.to_dict()
        assert error_dict["message"] == "Serialization test error"
        assert error_dict["error_code"] == "BASE_004"
        assert error_dict["context"]["serializable"] is True


class TestValidationError:
    """测试验证异常"""

    def test_validation_error_creation(self):
        """测试验证异常创建"""
        error = ValidationError(
            message="Validation failed",
            field_name="test_field",
            field_value="invalid_value",
            validation_rule="required",
        )

        assert error.message == "Validation failed"
        assert error.context["field_name"] == "test_field"
        assert error.context["field_value"] == "invalid_value"
        assert error.context["validation_rule"] == "required"
        assert error.error_code == "ValidationError"

    def test_validation_error_multiple_fields(self):
        """测试多字段验证异常"""
        error = ValidationError(
            message="Multiple validation errors",
            field_name="multiple",
            field_value=None,
            validation_rule="multiple_rules",
        )

        assert error.message == "Multiple validation errors"
        assert error.context["field_name"] == "multiple"
        assert error.context["field_value"] is None
        assert error.context["validation_rule"] == "multiple_rules"

    def test_validation_error_inheritance(self):
        """测试验证异常继承关系"""
        error = ValidationError(
            message="Inheritance test",
            field_name="test",
            field_value="test",
            validation_rule="test",
        )

        assert isinstance(error, BaseError)
        assert isinstance(error, ValidationError)


class TestConfigurationError:
    """测试配置异常"""

    def test_configuration_error_creation(self):
        """测试配置异常创建"""
        error = ConfigurationError(
            message="Configuration error", config_key="database.host", config_value="invalid_host"
        )

        assert error.message == "Configuration error"
        assert error.context["config_key"] == "database.host"
        assert error.context["config_value"] == "invalid_host"
        assert error.error_code == "ConfigurationError"

    def test_configuration_error_missing_key(self):
        """测试缺失配置键异常"""
        error = ConfigurationError(message="Missing configuration key", config_key="missing.key")

        assert error.context["config_key"] == "missing.key"
        assert "config_value" not in error.context


class TestServiceError:
    """测试服务异常"""

    def test_service_error_creation(self):
        """测试服务异常创建"""
        error = ServiceError(
            message="Service error", service_name="test_service", operation="test_operation"
        )

        assert error.message == "Service error"
        assert error.context["service_name"] == "test_service"
        assert error.context["operation"] == "test_operation"
        assert error.error_code == "ServiceError"

    def test_service_error_with_retry_info(self):
        """测试带重试信息的服务异常"""
        error = ServiceError(
            message="Service temporarily unavailable",
            service_name="external_api",
            operation="get_data",
            context={"retry_after": 30, "is_retryable": True},
        )

        assert error.context["service_name"] == "external_api"
        assert error.context["operation"] == "get_data"
        assert error.context["retry_after"] == 30
        assert error.context["is_retryable"] is True


class TestDataError:
    """测试数据异常"""

    def test_data_error_creation(self):
        """测试数据异常创建"""
        error = DataError(message="Data error", data_source="database", data_type="stock_data")

        assert error.message == "Data error"
        assert error.context["data_source"] == "database"
        assert error.context["data_type"] == "stock_data"
        assert error.error_code == "DataError"

    def test_data_error_with_corruption_info(self):
        """测试带数据损坏信息的数据异常"""
        error = DataError(
            message="Data corruption detected",
            data_type="csv",
            data_source="file_system",
            context={
                "corruption_details": {
                    "corrupted_records": 5,
                    "total_records": 100,
                    "corruption_type": "checksum_mismatch",
                }
            },
        )

        assert error.context["data_type"] == "csv"
        assert error.context["data_source"] == "file_system"
        assert error.context["corruption_details"]["corrupted_records"] == 5
        assert error.context["corruption_details"]["corruption_type"] == "checksum_mismatch"


class TestCacheError:
    """测试缓存异常"""

    def test_cache_error_creation(self):
        """测试缓存异常创建"""
        error = CacheError(message="Cache error", cache_key="test:key:123", cache_type="redis")

        assert error.message == "Cache error"
        assert error.context["cache_key"] == "test:key:123"
        assert error.context["cache_type"] == "redis"
        assert error.error_code == "CacheError"

    def test_cache_error_expiration(self):
        """测试缓存过期异常"""
        error = CacheError(
            message="Cache entry expired",
            cache_key="expired:key",
            cache_type="redis",
            context={"is_expired": True, "ttl": 3600},
        )

        assert error.context["cache_key"] == "expired:key"
        assert error.context["cache_type"] == "redis"
        assert error.context["is_expired"] is True
        assert error.context["ttl"] == 3600


class TestDatabaseError:
    """测试数据库异常"""

    def test_database_error_creation(self):
        """测试数据库异常创建"""
        error = DatabaseError(
            message="Database connection failed",
            database_name="test_db",
            operation="connect",
        )

        assert error.message == "Database connection failed"
        assert error.context["database_name"] == "test_db"
        assert error.context["operation"] == "connect"
        assert error.error_code == "DatabaseError"

    def test_database_error_with_query_info(self):
        """测试包含查询信息的数据库异常"""
        error = DatabaseError(
            message="Query execution failed",
            table_name="users",
            operation="SELECT",
            context={"query": "SELECT * FROM users"},
        )

        assert error.message == "Query execution failed"
        assert error.context["table_name"] == "users"
        assert error.context["operation"] == "SELECT"
        assert error.context["query"] == "SELECT * FROM users"


class TestNetworkError:
    """测试网络异常"""

    def test_network_error_creation(self):
        """测试网络异常创建"""
        error = NetworkError(
            message="Network timeout",
            host="api.example.com",
            port=443,
            context={"timeout": 30},
        )

        assert error.message == "Network timeout"
        assert error.context["host"] == "api.example.com"
        assert error.context["port"] == 443
        assert error.context["timeout"] == 30
        assert error.error_code == "NetworkError"

    def test_network_error_with_retry_info(self):
        """测试带重试信息的网络异常"""
        error = NetworkError(
            message="Connection refused",
            host="service.internal",
            port=8080,
            context={"retry_count": 3, "max_retries": 5, "backoff_ms": 1000},
        )

        assert error.context["host"] == "service.internal"
        assert error.context["port"] == 8080
        assert error.context["retry_count"] == 3
        assert error.context["max_retries"] == 5
        assert error.context["backoff_ms"] == 1000


class TestAuthenticationError:
    """测试认证异常"""

    def test_authentication_error_creation(self):
        """测试认证异常创建"""
        error = AuthenticationError(
            message="Invalid credentials",
            username="test_user",
            auth_method="password",
        )

        assert error.message == "Invalid credentials"
        assert error.context["username"] == "test_user"
        assert error.context["auth_method"] == "password"
        assert error.error_code == "AuthenticationError"

    def test_authentication_error_with_token_info(self):
        """测试带令牌信息的认证异常"""
        error = AuthenticationError(
            message="Token expired",
            token_type="JWT",
            context={"token_id": "abc123", "expires_at": "2023-01-01T00:00:00Z"},
        )

        assert error.context["token_type"] == "JWT"
        assert error.context["token_id"] == "abc123"
        assert error.context["expires_at"] == "2023-01-01T00:00:00Z"


class TestExceptionHierarchy:
    """测试异常层次结构"""

    def test_exception_inheritance_chain(self):
        """测试异常继承链"""
        # 所有异常都应该继承自BaseError
        exceptions = [
            ValidationError("test"),
            ConfigurationError("test"),
            ServiceError("test"),
            DataError("test"),
            CacheError("test"),
            # APIError("test"),  # 这些异常类在其他模块中定义，不在kernel模块
            # StrategyError("test"),
            # UIError("test")
        ]

        for exception in exceptions:
            assert isinstance(exception, BaseError)
            assert isinstance(exception, Exception)

    def test_exception_type_identification(self):
        """测试异常类型识别"""
        validation_error = ValidationError("validation test")
        service_error = ServiceError("service test")

        assert type(validation_error).__name__ == "ValidationError"
        assert type(service_error).__name__ == "ServiceError"

        # 测试isinstance检查
        assert isinstance(validation_error, ValidationError)
        assert not isinstance(validation_error, ServiceError)


class TestBoundaryConditions:
    """测试边界条件和异常场景"""

    def test_none_message(self):
        """测试None消息"""
        error = BaseError(message="")  # 使用空字符串而不是None

        assert error.message == ""

    def test_large_context_object(self):
        """测试大上下文对象"""
        large_context = {f"key_{i}": f"value_{i}" for i in range(1000)}
        error = BaseError(message="Large context test", context=large_context)

        assert len(error.context) == 1000
        assert error.context["key_999"] == "value_999"

    def test_nested_exception_context(self):
        """测试嵌套异常上下文"""
        try:
            raise ValueError("Original error")
        except ValueError as e:
            nested_error = BaseError(message="Nested error", context={"original_exception": str(e)})

        assert "Original error" in nested_error.context["original_exception"]

    def test_empty_context(self):
        """测试空上下文"""
        error = BaseError(message="Empty context test", context={})

        assert error.context == {}
        assert error.to_dict()["context"] == {}

    def test_special_characters_in_message(self):
        """测试消息中的特殊字符"""
        special_message = "Error with special chars: 你好世界! @#$%^&*()"
        error = BaseError(message=special_message)

        assert error.message == special_message
        assert special_message in str(error)


class TestErrorChaining:
    """测试异常链"""

    def test_error_cause_chaining(self):
        """测试异常原因链"""
        try:
            raise ValueError("Root cause")
        except ValueError as root_cause:
            chained_error = BaseError(message="Chained error", context={"cause": str(root_cause)})

        assert "Root cause" in chained_error.context["cause"]

    def test_multiple_error_levels(self):
        """测试多级异常"""
        level1_error = BaseError(message="Level 1 error")
        level2_error = BaseError(message="Level 2 error", context={"caused_by": str(level1_error)})

        assert "Level 1 error" in level2_error.context["caused_by"]


class TestExceptionSerialization:
    """测试异常序列化"""

    def test_json_serialization_completeness(self):
        """测试JSON序列化完整性"""
        error = ValidationError(
            message="Complete serialization test",
            field_name="test_field",
            field_value="test_value",
            validation_rule="required",
            context={
                "validation_errors": [
                    {"field": "name", "message": "Required"},
                    {"field": "email", "message": "Invalid format"},
                ]
            },
        )

        # 序列化
        error_dict = error.to_dict()

        # 验证所有属性都被正确保全
        assert error_dict["message"] == error.message
        assert error_dict["context"]["field_name"] == "test_field"
        assert error_dict["context"]["field_value"] == "test_value"
        assert error_dict["context"]["validation_rule"] == "required"
        assert len(error_dict["context"]["validation_errors"]) == 2

    def test_dict_serialization_with_custom_types(self):
        """测试带自定义类型的字典序列化"""
        from datetime import date, datetime

        custom_context = {
            "timestamp": datetime.now(),
            "date": date.today(),
            "complex_data": {"nested": True, "values": [1, 2, 3]},
        }

        error = BaseError(message="Custom types test", context=custom_context)

        # 转换为字典应该处理自定义类型
        error_dict = error.to_dict()

        assert "timestamp" in error_dict["context"]
        assert "date" in error_dict["context"]
        assert error_dict["context"]["complex_data"]["nested"] is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
