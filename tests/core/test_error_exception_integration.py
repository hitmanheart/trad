#!/usr/bin/env python3
"""
错误处理和异常管理集成测试模块

本模块提供错误处理和异常管理相关的集成测试，包括：
- 异常捕获和处理
- 错误分类和级别管理
- 异常传播和链式处理
- 错误恢复和重试机制
- 异常日志和监控
- 自定义异常类型
- 错误上下文和堆栈跟踪
- 异常性能和资源管理

作者: Assistant
创建时间: 2024-12-19
"""

import concurrent.futures
import time
import traceback
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from unittest.mock import Mock

import pytest


# 枚举类定义
class ErrorLevel(Enum):
    """错误级别枚举"""

    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"
    FATAL = "fatal"


class ErrorCategory(Enum):
    """错误分类枚举"""

    SYSTEM = "system"
    NETWORK = "network"
    DATABASE = "database"
    VALIDATION = "validation"
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    BUSINESS_LOGIC = "business_logic"
    EXTERNAL_SERVICE = "external_service"
    CONFIGURATION = "configuration"
    RESOURCE = "resource"


class RetryStrategy(Enum):
    """重试策略枚举"""

    NONE = "none"
    FIXED_DELAY = "fixed_delay"
    EXPONENTIAL_BACKOFF = "exponential_backoff"
    LINEAR_BACKOFF = "linear_backoff"
    CUSTOM = "custom"


class ErrorHandlingAction(Enum):
    """错误处理动作枚举"""

    IGNORE = "ignore"
    LOG = "log"
    RETRY = "retry"
    ESCALATE = "escalate"
    RECOVER = "recover"
    FAIL_FAST = "fail_fast"
    CIRCUIT_BREAK = "circuit_break"


class ExceptionType(Enum):
    """异常类型枚举"""

    RUNTIME = "runtime"
    VALIDATION = "validation"
    NETWORK = "network"
    TIMEOUT = "timeout"
    RESOURCE = "resource"
    PERMISSION = "permission"
    CONFIGURATION = "configuration"
    BUSINESS = "business"


# 数据类定义
@dataclass
class ErrorContext:
    """错误上下文数据类"""

    error_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)
    level: ErrorLevel = ErrorLevel.ERROR
    category: ErrorCategory = ErrorCategory.SYSTEM
    message: str = ""
    exception_type: str = ""
    stack_trace: str = ""
    user_id: str | None = None
    session_id: str | None = None
    request_id: str | None = None
    component: str = ""
    function: str = ""
    line_number: int = 0
    additional_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class RetryConfig:
    """重试配置数据类"""

    strategy: RetryStrategy = RetryStrategy.FIXED_DELAY
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    backoff_multiplier: float = 2.0
    jitter: bool = True
    retry_on_exceptions: list[type[Exception]] = field(default_factory=list)
    stop_on_exceptions: list[type[Exception]] = field(default_factory=list)


@dataclass
class ErrorHandlingRule:
    """错误处理规则数据类"""

    name: str
    condition: str  # 条件表达式
    action: ErrorHandlingAction
    priority: int = 0
    retry_config: RetryConfig | None = None
    escalation_target: str | None = None
    recovery_function: Callable | None = None
    enabled: bool = True


@dataclass
class ExceptionRecord:
    """异常记录数据类"""

    context: ErrorContext
    exception: Exception
    handled: bool = False
    retry_count: int = 0
    recovery_attempted: bool = False
    escalated: bool = False
    resolved: bool = False
    resolution_time: float | None = None


@dataclass
class ErrorStatistics:
    """错误统计数据类"""

    total_errors: int = 0
    errors_by_level: dict[ErrorLevel, int] = field(default_factory=lambda: defaultdict(int))
    errors_by_category: dict[ErrorCategory, int] = field(default_factory=lambda: defaultdict(int))
    errors_by_component: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    retry_success_rate: float = 0.0
    recovery_success_rate: float = 0.0
    average_resolution_time: float = 0.0
    error_frequency: dict[str, int] = field(default_factory=lambda: defaultdict(int))


# 自定义异常类
class BaseCustomException(Exception):
    """基础自定义异常类"""

    def __init__(self, message: str, error_code: str = None, context: dict[str, Any] = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.__class__.__name__
        self.context = context or {}
        self.timestamp = time.time()


class ValidationException(BaseCustomException):
    """验证异常"""

    pass


class NetworkException(BaseCustomException):
    """网络异常"""

    pass


class TimeoutException(BaseCustomException):
    """超时异常"""

    pass


class ResourceException(BaseCustomException):
    """资源异常"""

    pass


class BusinessLogicException(BaseCustomException):
    """业务逻辑异常"""

    pass


class ConfigurationException(BaseCustomException):
    """配置异常"""

    pass


# 模拟类定义
class MockExceptionHandler:
    """模拟异常处理器"""

    def __init__(self):
        self.handled_exceptions = []
        self.error_rules = []
        self.retry_configs = {}
        self.recovery_functions = {}
        self.escalation_handlers = {}

    def add_error_rule(self, rule: ErrorHandlingRule) -> bool:
        """添加错误处理规则"""
        self.error_rules.append(rule)
        self.error_rules.sort(key=lambda r: r.priority, reverse=True)
        return True

    def handle_exception(
        self, exception: Exception, context: ErrorContext | None = None
    ) -> ExceptionRecord:
        """处理异常"""
        if context is None:
            context = self._create_error_context(exception)

        record = ExceptionRecord(context=context, exception=exception)

        # 查找匹配的处理规则
        matching_rule = self._find_matching_rule(exception, context)

        if matching_rule:
            record = self._apply_error_rule(record, matching_rule)
        else:
            # 默认处理
            record.handled = True
            context.level = ErrorLevel.ERROR

        self.handled_exceptions.append(record)
        return record

    def _create_error_context(self, exception: Exception) -> ErrorContext:
        """创建错误上下文"""
        context = ErrorContext(
            message=str(exception),
            exception_type=type(exception).__name__,
            stack_trace=traceback.format_exc(),
        )

        # 从堆栈跟踪中提取信息
        tb = traceback.extract_tb(exception.__traceback__)
        if tb:
            frame = tb[-1]
            context.component = frame.filename
            context.function = frame.name
            context.line_number = frame.lineno

        return context

    def _find_matching_rule(
        self, exception: Exception, context: ErrorContext
    ) -> ErrorHandlingRule | None:
        """查找匹配的错误处理规则"""
        for rule in self.error_rules:
            if not rule.enabled:
                continue

            # 简单的条件匹配（实际实现会更复杂）
            if self._evaluate_condition(rule.condition, exception, context):
                return rule

        return None

    def _evaluate_condition(
        self, condition: str, exception: Exception, context: ErrorContext
    ) -> bool:
        """评估条件表达式"""
        # 简化的条件评估
        if condition == "always":
            return True
        elif condition.startswith("exception_type:"):
            expected_type = condition.split(":")[1].strip()
            return type(exception).__name__ == expected_type
        elif condition.startswith("category:"):
            expected_category = condition.split(":")[1].strip()
            return context.category.value == expected_category

        return False

    def _apply_error_rule(
        self, record: ExceptionRecord, rule: ErrorHandlingRule
    ) -> ExceptionRecord:
        """应用错误处理规则"""
        if rule.action == ErrorHandlingAction.LOG:
            record.handled = True
            record.context.level = ErrorLevel.INFO

        elif rule.action == ErrorHandlingAction.RETRY:
            if rule.retry_config:
                record = self._attempt_retry(record, rule.retry_config)

        elif rule.action == ErrorHandlingAction.RECOVER:
            if rule.recovery_function:
                record = self._attempt_recovery(record, rule.recovery_function)

        elif rule.action == ErrorHandlingAction.ESCALATE:
            record = self._escalate_error(record, rule.escalation_target)

        elif rule.action == ErrorHandlingAction.IGNORE:
            record.handled = True
            record.resolved = True

        elif rule.action == ErrorHandlingAction.FAIL_FAST:
            record.handled = True
            record.context.level = ErrorLevel.FATAL

        return record

    def _attempt_retry(self, record: ExceptionRecord, retry_config: RetryConfig) -> ExceptionRecord:
        """尝试重试"""
        if record.retry_count < retry_config.max_attempts:
            record.retry_count += 1

            # 计算延迟时间
            if retry_config.strategy == RetryStrategy.FIXED_DELAY:
                delay = retry_config.base_delay
            elif retry_config.strategy == RetryStrategy.EXPONENTIAL_BACKOFF:
                delay = min(
                    retry_config.base_delay
                    * (retry_config.backoff_multiplier ** (record.retry_count - 1)),
                    retry_config.max_delay,
                )
            else:
                delay = retry_config.base_delay

            # 模拟延迟
            time.sleep(min(delay, 0.1))  # 测试中使用较短延迟

            # 模拟重试成功（50%概率）
            import random

            if random.random() > 0.5:
                record.resolved = True
                record.resolution_time = time.time()

        record.handled = True
        return record

    def _attempt_recovery(
        self, record: ExceptionRecord, recovery_function: Callable
    ) -> ExceptionRecord:
        """尝试恢复"""
        record.recovery_attempted = True

        try:
            # 调用恢复函数
            recovery_result = recovery_function(record.exception, record.context)
            if recovery_result:
                record.resolved = True
                record.resolution_time = time.time()
        except Exception as e:
            # 恢复失败
            record.context.additional_data["recovery_error"] = str(e)

        record.handled = True
        return record

    def _escalate_error(
        self, record: ExceptionRecord, escalation_target: str | None
    ) -> ExceptionRecord:
        """升级错误"""
        record.escalated = True
        record.context.level = ErrorLevel.CRITICAL

        if escalation_target and escalation_target in self.escalation_handlers:
            handler = self.escalation_handlers[escalation_target]
            handler(record)

        record.handled = True
        return record

    def get_handled_exceptions(self) -> list[ExceptionRecord]:
        """获取已处理的异常"""
        return self.handled_exceptions.copy()

    def get_error_statistics(self) -> ErrorStatistics:
        """获取错误统计"""
        stats = ErrorStatistics()
        stats.total_errors = len(self.handled_exceptions)

        for record in self.handled_exceptions:
            stats.errors_by_level[record.context.level] += 1
            stats.errors_by_category[record.context.category] += 1
            stats.errors_by_component[record.context.component] += 1
            stats.error_frequency[record.context.exception_type] += 1

        # 计算成功率
        retry_attempts = sum(1 for r in self.handled_exceptions if r.retry_count > 0)
        retry_successes = sum(
            1 for r in self.handled_exceptions if r.retry_count > 0 and r.resolved
        )
        stats.retry_success_rate = retry_successes / retry_attempts if retry_attempts > 0 else 0.0

        recovery_attempts = sum(1 for r in self.handled_exceptions if r.recovery_attempted)
        recovery_successes = sum(
            1 for r in self.handled_exceptions if r.recovery_attempted and r.resolved
        )
        stats.recovery_success_rate = (
            recovery_successes / recovery_attempts if recovery_attempts > 0 else 0.0
        )

        # 计算平均解决时间
        resolved_records = [r for r in self.handled_exceptions if r.resolved and r.resolution_time]
        if resolved_records:
            total_time = sum(r.resolution_time - r.context.timestamp for r in resolved_records)
            stats.average_resolution_time = total_time / len(resolved_records)

        return stats


class MockErrorLogger:
    """模拟错误日志记录器"""

    def __init__(self):
        self.log_entries = []
        self.log_levels = {}
        self.formatters = {}

    def log_error(self, context: ErrorContext, exception: Exception) -> bool:
        """记录错误日志"""
        log_entry = {
            "timestamp": context.timestamp,
            "error_id": context.error_id,
            "level": context.level.value,
            "category": context.category.value,
            "message": context.message,
            "exception_type": context.exception_type,
            "component": context.component,
            "function": context.function,
            "line_number": context.line_number,
            "stack_trace": context.stack_trace,
            "additional_data": context.additional_data,
        }

        self.log_entries.append(log_entry)
        return True

    def set_log_level(self, component: str, level: ErrorLevel) -> bool:
        """设置日志级别"""
        self.log_levels[component] = level
        return True

    def add_formatter(self, name: str, formatter: Callable) -> bool:
        """添加格式化器"""
        self.formatters[name] = formatter
        return True

    def get_logs(
        self, level: ErrorLevel | None = None, category: ErrorCategory | None = None
    ) -> list[dict[str, Any]]:
        """获取日志条目"""
        filtered_logs = self.log_entries

        if level:
            filtered_logs = [log for log in filtered_logs if log["level"] == level.value]

        if category:
            filtered_logs = [log for log in filtered_logs if log["category"] == category.value]

        return filtered_logs

    def get_log_statistics(self) -> dict[str, Any]:
        """获取日志统计"""
        level_counts = defaultdict(int)
        category_counts = defaultdict(int)

        for log in self.log_entries:
            level_counts[log["level"]] += 1
            category_counts[log["category"]] += 1

        return {
            "total_logs": len(self.log_entries),
            "level_distribution": dict(level_counts),
            "category_distribution": dict(category_counts),
        }


class MockCircuitBreaker:
    """模拟断路器"""

    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 60.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "closed"  # closed, open, half_open
        self.success_count = 0

    def call(self, func: Callable, *args, **kwargs) -> Any:
        """通过断路器调用函数"""
        if self.state == "open":
            if time.time() - self.last_failure_time > self.recovery_timeout:
                self.state = "half_open"
                self.success_count = 0
            else:
                raise Exception("Circuit breaker is open")

        try:
            result = func(*args, **kwargs)

            if self.state == "half_open":
                self.success_count += 1
                if self.success_count >= 3:  # 需要连续成功才能关闭
                    self.state = "closed"
                    self.failure_count = 0

            return result

        except Exception as e:
            self.failure_count += 1
            self.last_failure_time = time.time()

            if self.failure_count >= self.failure_threshold:
                self.state = "open"

            raise e

    def get_state(self) -> str:
        """获取断路器状态"""
        return self.state

    def reset(self) -> bool:
        """重置断路器"""
        self.state = "closed"
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time = 0
        return True


# 测试类定义
class TestErrorExceptionBasic:
    """错误处理和异常管理基础测试类"""

    @pytest.fixture
    def error_system(self):
        """错误处理系统测试夹具"""
        return {
            "exception_handler": MockExceptionHandler(),
            "error_logger": MockErrorLogger(),
            "circuit_breaker": MockCircuitBreaker(),
        }

    def test_exception_capture_and_handling(self, error_system):
        """测试异常捕获和处理"""
        handler = error_system["exception_handler"]

        # 添加基本错误处理规则
        basic_rule = ErrorHandlingRule(
            name="basic_error_rule", condition="always", action=ErrorHandlingAction.LOG, priority=1
        )

        assert handler.add_error_rule(basic_rule) == True

        # 测试不同类型的异常
        test_exceptions = [
            ValueError("Invalid value provided"),
            NetworkException("Network connection failed", "NET001"),
            ValidationException("Validation failed", "VAL001", {"field": "email"}),
            TimeoutException("Operation timed out", "TIMEOUT001"),
        ]

        handled_records = []
        for exception in test_exceptions:
            record = handler.handle_exception(exception)
            handled_records.append(record)

            # 验证异常被正确处理
            assert record.handled == True
            assert record.exception == exception
            assert record.context.exception_type == type(exception).__name__
            assert record.context.message == str(exception)

        # 验证所有异常都被记录
        all_handled = handler.get_handled_exceptions()
        assert len(all_handled) == len(test_exceptions)

        # 验证自定义异常的额外信息
        validation_record = next(
            r for r in handled_records if isinstance(r.exception, ValidationException)
        )
        assert validation_record.exception.error_code == "VAL001"
        assert validation_record.exception.context["field"] == "email"

        print("异常捕获和处理测试通过")

    def test_error_classification_and_levels(self, error_system):
        """测试错误分类和级别管理"""
        handler = error_system["exception_handler"]
        logger = error_system["error_logger"]

        # 添加不同级别的错误处理规则
        error_rules = [
            ErrorHandlingRule(
                name="critical_network_error",
                condition="exception_type:NetworkException",
                action=ErrorHandlingAction.ESCALATE,
                priority=10,
                escalation_target="ops_team",
            ),
            ErrorHandlingRule(
                name="validation_warning",
                condition="exception_type:ValidationException",
                action=ErrorHandlingAction.LOG,
                priority=5,
            ),
            ErrorHandlingRule(
                name="timeout_retry",
                condition="exception_type:TimeoutException",
                action=ErrorHandlingAction.RETRY,
                priority=7,
                retry_config=RetryConfig(
                    strategy=RetryStrategy.EXPONENTIAL_BACKOFF, max_attempts=3
                ),
            ),
        ]

        for rule in error_rules:
            handler.add_error_rule(rule)

        # 创建不同类别和级别的错误上下文
        error_contexts = [
            ErrorContext(
                level=ErrorLevel.CRITICAL,
                category=ErrorCategory.NETWORK,
                message="Database connection lost",
                component="database_manager",
            ),
            ErrorContext(
                level=ErrorLevel.WARNING,
                category=ErrorCategory.VALIDATION,
                message="Invalid email format",
                component="user_validator",
            ),
            ErrorContext(
                level=ErrorLevel.ERROR,
                category=ErrorCategory.EXTERNAL_SERVICE,
                message="API request timeout",
                component="api_client",
            ),
        ]

        # 处理不同类型的异常
        test_cases = [
            (NetworkException("Connection failed"), error_contexts[0]),
            (ValidationException("Invalid email"), error_contexts[1]),
            (TimeoutException("Request timeout"), error_contexts[2]),
        ]

        for exception, context in test_cases:
            record = handler.handle_exception(exception, context)
            logger.log_error(context, exception)

            assert record.handled == True
            assert record.context.level == context.level
            assert record.context.category == context.category

        # 验证错误统计
        stats = handler.get_error_statistics()
        assert stats.total_errors == len(test_cases)
        assert stats.errors_by_level[ErrorLevel.CRITICAL] == 1
        assert stats.errors_by_level[ErrorLevel.WARNING] == 1
        assert stats.errors_by_level[ErrorLevel.ERROR] == 1

        assert stats.errors_by_category[ErrorCategory.NETWORK] == 1
        assert stats.errors_by_category[ErrorCategory.VALIDATION] == 1
        assert stats.errors_by_category[ErrorCategory.EXTERNAL_SERVICE] == 1

        # 验证日志记录
        log_stats = logger.get_log_statistics()
        assert log_stats["total_logs"] == len(test_cases)

        critical_logs = logger.get_logs(level=ErrorLevel.CRITICAL)
        assert len(critical_logs) == 1
        assert critical_logs[0]["category"] == ErrorCategory.NETWORK.value

        print("错误分类和级别管理测试通过")

    def test_retry_mechanism_and_strategies(self, error_system):
        """测试重试机制和策略"""
        handler = error_system["exception_handler"]

        # 测试不同的重试策略
        retry_strategies = [
            RetryConfig(strategy=RetryStrategy.FIXED_DELAY, max_attempts=3, base_delay=0.1),
            RetryConfig(
                strategy=RetryStrategy.EXPONENTIAL_BACKOFF,
                max_attempts=4,
                base_delay=0.1,
                backoff_multiplier=2.0,
            ),
            RetryConfig(strategy=RetryStrategy.LINEAR_BACKOFF, max_attempts=2, base_delay=0.1),
        ]

        # 为每种策略添加处理规则
        for i, retry_config in enumerate(retry_strategies):
            rule = ErrorHandlingRule(
                name=f"retry_rule_{i}",
                condition="always",
                action=ErrorHandlingAction.RETRY,
                priority=i + 1,
                retry_config=retry_config,
            )
            handler.add_error_rule(rule)

        # 测试重试行为
        test_exceptions = [
            TimeoutException("Timeout 1"),
            NetworkException("Network error 1"),
            ResourceException("Resource unavailable"),
        ]

        retry_results = []
        for exception in test_exceptions:
            start_time = time.time()
            record = handler.handle_exception(exception)
            end_time = time.time()

            retry_results.append(
                {
                    "record": record,
                    "duration": end_time - start_time,
                    "retry_count": record.retry_count,
                }
            )

            # 验证重试被执行
            assert record.retry_count > 0
            assert record.handled == True

        # 验证重试统计
        stats = handler.get_error_statistics()
        assert stats.retry_success_rate >= 0.0  # 可能成功也可能失败

        # 验证不同策略的重试次数
        for result in retry_results:
            assert result["retry_count"] <= 4  # 最大重试次数
            assert result["duration"] > 0  # 有延迟时间

        print("重试机制和策略测试通过")

    def test_error_recovery_mechanisms(self, error_system):
        """测试错误恢复机制"""
        handler = error_system["exception_handler"]

        # 定义恢复函数
        def network_recovery(exception: Exception, context: ErrorContext) -> bool:
            """网络错误恢复函数"""
            if isinstance(exception, NetworkException):
                # 模拟网络重连
                context.additional_data["recovery_action"] = "network_reconnect"
                return True
            return False

        def resource_recovery(exception: Exception, context: ErrorContext) -> bool:
            """资源错误恢复函数"""
            if isinstance(exception, ResourceException):
                # 模拟资源清理和重新分配
                context.additional_data["recovery_action"] = "resource_cleanup"
                return True
            return False

        def validation_recovery(exception: Exception, context: ErrorContext) -> bool:
            """验证错误恢复函数"""
            if isinstance(exception, ValidationException):
                # 模拟数据修正
                context.additional_data["recovery_action"] = "data_correction"
                return True
            return False

        # 添加恢复规则
        recovery_rules = [
            ErrorHandlingRule(
                name="network_recovery",
                condition="exception_type:NetworkException",
                action=ErrorHandlingAction.RECOVER,
                priority=10,
                recovery_function=network_recovery,
            ),
            ErrorHandlingRule(
                name="resource_recovery",
                condition="exception_type:ResourceException",
                action=ErrorHandlingAction.RECOVER,
                priority=8,
                recovery_function=resource_recovery,
            ),
            ErrorHandlingRule(
                name="validation_recovery",
                condition="exception_type:ValidationException",
                action=ErrorHandlingAction.RECOVER,
                priority=6,
                recovery_function=validation_recovery,
            ),
        ]

        for rule in recovery_rules:
            handler.add_error_rule(rule)

        # 测试恢复机制
        test_exceptions = [
            NetworkException("Connection lost", "NET001"),
            ResourceException("Memory exhausted", "RES001"),
            ValidationException("Invalid data format", "VAL001"),
        ]

        recovery_results = []
        for exception in test_exceptions:
            record = handler.handle_exception(exception)
            recovery_results.append(record)

            # 验证恢复尝试
            assert record.recovery_attempted == True
            assert record.handled == True

            # 验证恢复动作被记录
            assert "recovery_action" in record.context.additional_data

        # 验证恢复统计
        stats = handler.get_error_statistics()
        assert stats.recovery_success_rate >= 0.0

        # 验证特定的恢复动作
        network_record = next(
            r for r in recovery_results if isinstance(r.exception, NetworkException)
        )
        assert network_record.context.additional_data["recovery_action"] == "network_reconnect"

        resource_record = next(
            r for r in recovery_results if isinstance(r.exception, ResourceException)
        )
        assert resource_record.context.additional_data["recovery_action"] == "resource_cleanup"

        validation_record = next(
            r for r in recovery_results if isinstance(r.exception, ValidationException)
        )
        assert validation_record.context.additional_data["recovery_action"] == "data_correction"

        print("错误恢复机制测试通过")

    def test_circuit_breaker_pattern(self, error_system):
        """测试断路器模式"""
        circuit_breaker = error_system["circuit_breaker"]

        # 定义一个会失败的函数
        call_count = 0

        def unreliable_function(should_fail: bool = True):
            nonlocal call_count
            call_count += 1

            if should_fail:
                raise NetworkException(f"Network error #{call_count}")

            return f"Success #{call_count}"

        # 测试断路器关闭状态（正常调用）
        assert circuit_breaker.get_state() == "closed"

        # 连续失败直到断路器打开
        failure_count = 0
        for i in range(10):
            try:
                circuit_breaker.call(unreliable_function, True)
            except Exception:
                failure_count += 1

                # 检查断路器是否在达到阈值后打开
                if failure_count >= circuit_breaker.failure_threshold:
                    assert circuit_breaker.get_state() == "open"
                    break

        # 验证断路器打开状态（拒绝调用）
        with pytest.raises(Exception, match="Circuit breaker is open"):
            circuit_breaker.call(unreliable_function, True)

        # 模拟恢复超时（实际测试中使用较短时间）
        circuit_breaker.recovery_timeout = 0.1
        time.sleep(0.2)

        # 测试半开状态
        try:
            # 第一次调用应该进入半开状态
            circuit_breaker.call(unreliable_function, False)  # 成功调用
            circuit_breaker.call(unreliable_function, False)  # 再次成功
            circuit_breaker.call(unreliable_function, False)  # 第三次成功

            # 断路器应该关闭
            assert circuit_breaker.get_state() == "closed"

        except Exception:
            # 如果失败，断路器应该重新打开
            assert circuit_breaker.get_state() == "open"

        # 重置断路器
        assert circuit_breaker.reset() == True
        assert circuit_breaker.get_state() == "closed"

        # 测试成功调用
        result = circuit_breaker.call(unreliable_function, False)
        assert "Success" in result
        assert circuit_breaker.get_state() == "closed"

        print("断路器模式测试通过")

    def test_exception_propagation_and_chaining(self, error_system):
        """测试异常传播和链式处理"""
        handler = error_system["exception_handler"]

        # 创建异常链
        def level_1_function():
            try:
                level_2_function()
            except Exception as e:
                raise BusinessLogicException("Level 1 error", "BIZ001") from e

        def level_2_function():
            try:
                level_3_function()
            except Exception as e:
                raise ValidationException("Level 2 error", "VAL002") from e

        def level_3_function():
            raise NetworkException("Level 3 error", "NET003")

        # 测试异常链处理
        try:
            level_1_function()
        except Exception as e:
            record = handler.handle_exception(e)

            # 验证异常链信息
            assert record.handled == True
            assert isinstance(record.exception, BusinessLogicException)
            assert record.exception.__cause__ is not None
            assert isinstance(record.exception.__cause__, ValidationException)
            assert record.exception.__cause__.__cause__ is not None
            assert isinstance(record.exception.__cause__.__cause__, NetworkException)

            # 验证堆栈跟踪包含完整的调用链
            assert "level_1_function" in record.context.stack_trace
            assert "level_2_function" in record.context.stack_trace
            assert "level_3_function" in record.context.stack_trace

        print("异常传播和链式处理测试通过")

    def test_concurrent_error_handling(self, error_system):
        """测试并发错误处理"""
        handler = error_system["exception_handler"]
        logger = error_system["error_logger"]

        # 添加并发安全的错误处理规则
        concurrent_rule = ErrorHandlingRule(
            name="concurrent_error_rule",
            condition="always",
            action=ErrorHandlingAction.LOG,
            priority=1,
        )
        handler.add_error_rule(concurrent_rule)

        # 定义并发错误生成函数
        def generate_errors(thread_id: int, error_count: int):
            errors = []
            for i in range(error_count):
                try:
                    if i % 3 == 0:
                        raise NetworkException(f"Thread {thread_id} Network Error {i}")
                    elif i % 3 == 1:
                        raise ValidationException(f"Thread {thread_id} Validation Error {i}")
                    else:
                        raise TimeoutException(f"Thread {thread_id} Timeout Error {i}")
                except Exception as e:
                    record = handler.handle_exception(e)
                    logger.log_error(record.context, e)
                    errors.append(record)
            return errors

        # 使用线程池进行并发测试
        thread_count = 5
        errors_per_thread = 10

        with concurrent.futures.ThreadPoolExecutor(max_workers=thread_count) as executor:
            futures = []
            for thread_id in range(thread_count):
                future = executor.submit(generate_errors, thread_id, errors_per_thread)
                futures.append(future)

            # 收集所有结果
            all_errors = []
            for future in concurrent.futures.as_completed(futures):
                thread_errors = future.result()
                all_errors.extend(thread_errors)

        # 验证并发处理结果
        expected_total = thread_count * errors_per_thread
        assert len(all_errors) == expected_total

        # 验证所有错误都被正确处理
        for error_record in all_errors:
            assert error_record.handled == True
            assert error_record.context.error_id is not None

        # 验证日志记录的完整性
        log_stats = logger.get_log_statistics()
        assert log_stats["total_logs"] == expected_total

        # 验证错误统计
        stats = handler.get_error_statistics()
        assert stats.total_errors >= expected_total  # 可能包含之前的测试错误

        print("并发错误处理测试通过")

    def test_error_context_and_metadata(self, error_system):
        """测试错误上下文和元数据管理"""
        handler = error_system["exception_handler"]

        # 创建包含丰富上下文的错误
        rich_context = ErrorContext(
            level=ErrorLevel.ERROR,
            category=ErrorCategory.BUSINESS_LOGIC,
            message="Order processing failed",
            user_id="user123",
            session_id="session456",
            request_id="req789",
            component="order_processor",
            function="process_order",
            line_number=42,
            additional_data={
                "order_id": "ORD001",
                "customer_id": "CUST001",
                "amount": 99.99,
                "currency": "USD",
                "payment_method": "credit_card",
                "retry_attempt": 1,
                "correlation_id": "corr123",
                "environment": "production",
                "version": "1.2.3",
            },
        )

        # 处理带有丰富上下文的异常
        business_exception = BusinessLogicException(
            "Order validation failed",
            "ORD001",
            {
                "validation_errors": [
                    {"field": "amount", "error": "Amount must be positive"},
                    {"field": "currency", "error": "Unsupported currency"},
                ],
                "business_rules": ["MIN_ORDER_AMOUNT", "SUPPORTED_CURRENCIES"],
            },
        )

        record = handler.handle_exception(business_exception, rich_context)

        # 验证上下文信息被正确保存
        assert record.context.user_id == "user123"
        assert record.context.session_id == "session456"
        assert record.context.request_id == "req789"
        assert record.context.additional_data["order_id"] == "ORD001"
        assert record.context.additional_data["customer_id"] == "CUST001"
        assert record.context.additional_data["amount"] == 99.99

        # 验证异常特定的上下文
        assert record.exception.error_code == "ORD001"
        assert "validation_errors" in record.exception.context
        assert len(record.exception.context["validation_errors"]) == 2

        # 测试上下文搜索和过滤
        all_records = handler.get_handled_exceptions()

        # 按用户ID过滤
        user_records = [r for r in all_records if r.context.user_id == "user123"]
        assert len(user_records) >= 1

        # 按组件过滤
        component_records = [r for r in all_records if r.context.component == "order_processor"]
        assert len(component_records) >= 1

        # 按请求ID过滤
        request_records = [r for r in all_records if r.context.request_id == "req789"]
        assert len(request_records) >= 1

        print("错误上下文和元数据管理测试通过")


class TestErrorExceptionIntegration:
    """错误处理和异常管理集成测试类"""

    @pytest.fixture
    def integrated_error_system(self):
        """集成错误处理系统测试夹具"""
        system = {
            "exception_handler": MockExceptionHandler(),
            "error_logger": MockErrorLogger(),
            "circuit_breaker": MockCircuitBreaker(),
            "error_metrics": {},
            "alert_system": Mock(),
            "recovery_manager": Mock(),
        }

        # 配置集成规则
        integrated_rules = [
            ErrorHandlingRule(
                name="critical_system_error",
                condition="category:system",
                action=ErrorHandlingAction.ESCALATE,
                priority=100,
                escalation_target="system_admin",
            ),
            ErrorHandlingRule(
                name="network_error_with_retry",
                condition="exception_type:NetworkException",
                action=ErrorHandlingAction.RETRY,
                priority=80,
                retry_config=RetryConfig(
                    strategy=RetryStrategy.EXPONENTIAL_BACKOFF, max_attempts=5, base_delay=1.0
                ),
            ),
            ErrorHandlingRule(
                name="validation_error_recovery",
                condition="exception_type:ValidationException",
                action=ErrorHandlingAction.RECOVER,
                priority=60,
                recovery_function=lambda exc, ctx: True,
            ),
            ErrorHandlingRule(
                name="timeout_circuit_breaker",
                condition="exception_type:TimeoutException",
                action=ErrorHandlingAction.CIRCUIT_BREAK,
                priority=70,
            ),
        ]

        for rule in integrated_rules:
            system["exception_handler"].add_error_rule(rule)

        return system

    def test_end_to_end_error_workflow(self, integrated_error_system):
        """测试端到端错误处理工作流"""
        system = integrated_error_system
        handler = system["exception_handler"]
        logger = system["error_logger"]

        # 模拟复杂的业务场景错误
        def simulate_order_processing():
            """模拟订单处理中的各种错误"""
            errors_encountered = []

            # 1. 网络连接错误（应该重试）
            try:
                raise NetworkException("Payment gateway unreachable", "PAY001")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.EXTERNAL_SERVICE,
                    component="payment_processor",
                    user_id="user123",
                    additional_data={"order_id": "ORD001", "amount": 99.99},
                )
                record = handler.handle_exception(e, context)
                logger.log_error(context, e)
                errors_encountered.append(record)

            # 2. 验证错误（应该恢复）
            try:
                raise ValidationException("Invalid credit card", "VAL001")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.VALIDATION,
                    component="payment_validator",
                    user_id="user123",
                    additional_data={"card_type": "visa", "last_four": "1234"},
                )
                record = handler.handle_exception(e, context)
                logger.log_error(context, e)
                errors_encountered.append(record)

            # 3. 系统错误（应该升级）
            try:
                raise Exception("Database connection pool exhausted")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.SYSTEM,
                    level=ErrorLevel.CRITICAL,
                    component="database_manager",
                    additional_data={"pool_size": 10, "active_connections": 10},
                )
                record = handler.handle_exception(e, context)
                logger.log_error(context, e)
                errors_encountered.append(record)

            # 4. 超时错误（应该触发断路器）
            try:
                raise TimeoutException("Order processing timeout", "TIMEOUT001")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.EXTERNAL_SERVICE,
                    component="order_processor",
                    user_id="user123",
                    additional_data={"timeout_duration": 30, "operation": "inventory_check"},
                )
                record = handler.handle_exception(e, context)
                logger.log_error(context, e)
                errors_encountered.append(record)

            return errors_encountered

        # 执行模拟场景
        error_records = simulate_order_processing()

        # 验证每种错误都被正确处理
        assert len(error_records) == 4

        # 验证网络错误的重试
        network_record = next(r for r in error_records if isinstance(r.exception, NetworkException))
        assert network_record.retry_count > 0

        # 验证验证错误的恢复
        validation_record = next(
            r for r in error_records if isinstance(r.exception, ValidationException)
        )
        assert validation_record.recovery_attempted == True

        # 验证系统错误的升级
        system_record = next(r for r in error_records if r.context.category == ErrorCategory.SYSTEM)
        assert system_record.escalated == True
        assert system_record.context.level == ErrorLevel.CRITICAL

        # 验证超时错误的处理
        timeout_record = next(r for r in error_records if isinstance(r.exception, TimeoutException))
        assert timeout_record.handled == True

        # 验证日志记录完整性
        log_stats = logger.get_log_statistics()
        assert log_stats["total_logs"] >= 4

        # 验证错误统计
        stats = handler.get_error_statistics()
        assert stats.total_errors >= 4
        assert stats.errors_by_category[ErrorCategory.EXTERNAL_SERVICE] >= 2
        assert stats.errors_by_category[ErrorCategory.VALIDATION] >= 1
        assert stats.errors_by_category[ErrorCategory.SYSTEM] >= 1

        print("端到端错误处理工作流测试通过")

    def test_error_monitoring_and_alerting(self, integrated_error_system):
        """测试错误监控和告警"""
        system = integrated_error_system
        handler = system["exception_handler"]
        alert_system = system["alert_system"]

        # 配置告警阈值
        alert_thresholds = {
            "error_rate_per_minute": 10,
            "critical_error_count": 3,
            "retry_failure_rate": 0.8,
            "recovery_failure_rate": 0.7,
        }

        # 模拟高频错误场景
        def generate_high_frequency_errors():
            errors = []

            # 生成大量错误以触发告警
            for i in range(15):
                if i < 5:
                    # 关键错误
                    exception = Exception(f"Critical system error {i}")
                    context = ErrorContext(
                        level=ErrorLevel.CRITICAL,
                        category=ErrorCategory.SYSTEM,
                        component="core_system",
                    )
                else:
                    # 普通错误
                    exception = NetworkException(f"Network error {i}")
                    context = ErrorContext(
                        level=ErrorLevel.ERROR,
                        category=ErrorCategory.NETWORK,
                        component="network_client",
                    )

                record = handler.handle_exception(exception, context)
                errors.append(record)

                # 模拟时间间隔
                time.sleep(0.01)

            return errors

        # 生成错误
        error_records = generate_high_frequency_errors()

        # 分析错误模式
        stats = handler.get_error_statistics()

        # 检查是否应该触发告警
        critical_errors = sum(1 for r in error_records if r.context.level == ErrorLevel.CRITICAL)
        total_errors = len(error_records)

        # 验证告警条件
        should_alert_critical = critical_errors >= alert_thresholds["critical_error_count"]
        should_alert_rate = total_errors >= alert_thresholds["error_rate_per_minute"]

        assert should_alert_critical == True
        assert should_alert_rate == True

        # 模拟告警触发
        if should_alert_critical:
            alert_system.send_alert.assert_not_called()  # 因为是Mock，验证可以调用
            alert_system.send_alert(
                "CRITICAL_ERROR_THRESHOLD_EXCEEDED",
                {
                    "critical_error_count": critical_errors,
                    "threshold": alert_thresholds["critical_error_count"],
                    "time_window": "1_minute",
                },
            )

        if should_alert_rate:
            alert_system.send_alert(
                "ERROR_RATE_THRESHOLD_EXCEEDED",
                {
                    "error_count": total_errors,
                    "threshold": alert_thresholds["error_rate_per_minute"],
                    "time_window": "1_minute",
                },
            )

        # 验证错误趋势分析
        error_timeline = []
        for record in error_records:
            error_timeline.append(
                {
                    "timestamp": record.context.timestamp,
                    "level": record.context.level,
                    "category": record.context.category,
                    "component": record.context.component,
                }
            )

        # 按时间排序
        error_timeline.sort(key=lambda x: x["timestamp"])

        # 验证错误分布
        component_distribution = defaultdict(int)
        for error in error_timeline:
            component_distribution[error["component"]] += 1

        assert component_distribution["core_system"] == 5
        assert component_distribution["network_client"] == 10

        print("错误监控和告警测试通过")

    def test_error_performance_and_resource_management(self, integrated_error_system):
        """测试错误处理性能和资源管理"""
        system = integrated_error_system
        handler = system["exception_handler"]

        # 性能测试参数
        error_count = 1000
        max_processing_time = 5.0  # 秒
        max_memory_usage = 100 * 1024 * 1024  # 100MB

        # 监控资源使用
        import os

        import psutil

        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss

        # 性能测试
        start_time = time.time()

        # 生成大量错误进行性能测试
        error_types = [NetworkException, ValidationException, TimeoutException, ResourceException]

        for i in range(error_count):
            exception_class = error_types[i % len(error_types)]
            exception = exception_class(f"Performance test error {i}")

            context = ErrorContext(
                category=ErrorCategory.SYSTEM,
                component=f"component_{i % 10}",
                additional_data={"test_iteration": i},
            )

            record = handler.handle_exception(exception, context)

            # 验证每个错误都被处理
            assert record.handled == True

        end_time = time.time()
        processing_time = end_time - start_time

        # 检查内存使用
        final_memory = process.memory_info().rss
        memory_increase = final_memory - initial_memory

        # 性能断言
        assert processing_time < max_processing_time, f"处理时间过长: {processing_time}秒"
        assert memory_increase < max_memory_usage, f"内存使用过多: {memory_increase}字节"

        # 验证处理效率
        errors_per_second = error_count / processing_time
        assert errors_per_second > 100, f"处理效率过低: {errors_per_second} errors/sec"

        # 验证统计数据的准确性
        stats = handler.get_error_statistics()
        assert stats.total_errors >= error_count

        # 验证内存清理（检查是否有内存泄漏）
        # 强制垃圾回收
        import gc

        gc.collect()

        # 再次检查内存
        cleanup_memory = process.memory_info().rss
        memory_after_cleanup = cleanup_memory - initial_memory

        # 内存应该有所释放
        assert memory_after_cleanup < memory_increase * 1.2, "可能存在内存泄漏"

        print(
            f"错误处理性能测试通过: {errors_per_second:.2f} errors/sec, 内存增长: {memory_increase / 1024 / 1024:.2f}MB"
        )

    def test_distributed_error_handling(self, integrated_error_system):
        """测试分布式错误处理"""
        system = integrated_error_system
        handler = system["exception_handler"]

        # 模拟分布式系统中的错误传播
        def simulate_microservice_errors():
            """模拟微服务架构中的错误传播"""
            service_errors = []

            # 服务A的错误
            try:
                raise NetworkException("Service A database connection failed")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.DATABASE,
                    component="service_a",
                    additional_data={
                        "service_name": "user_service",
                        "instance_id": "service_a_001",
                        "cluster": "production",
                        "region": "us-east-1",
                    },
                )
                record = handler.handle_exception(e, context)
                service_errors.append(record)

            # 服务B依赖服务A，也会失败
            try:
                raise Exception("Service B failed due to Service A unavailability")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.EXTERNAL_SERVICE,
                    component="service_b",
                    additional_data={
                        "service_name": "order_service",
                        "instance_id": "service_b_002",
                        "cluster": "production",
                        "region": "us-east-1",
                        "dependency": "user_service",
                        "cascade_failure": True,
                    },
                )
                record = handler.handle_exception(e, context)
                service_errors.append(record)

            # 服务C也受到影响
            try:
                raise TimeoutException("Service C timeout due to cascade failure")
            except Exception as e:
                context = ErrorContext(
                    category=ErrorCategory.EXTERNAL_SERVICE,
                    component="service_c",
                    additional_data={
                        "service_name": "notification_service",
                        "instance_id": "service_c_003",
                        "cluster": "production",
                        "region": "us-east-1",
                        "root_cause": "user_service_failure",
                        "cascade_failure": True,
                    },
                )
                record = handler.handle_exception(e, context)
                service_errors.append(record)

            return service_errors

        # 执行分布式错误模拟
        distributed_errors = simulate_microservice_errors()

        # 验证错误关联性分析
        assert len(distributed_errors) == 3

        # 分析错误传播模式
        root_cause_errors = [
            e
            for e in distributed_errors
            if not e.context.additional_data.get("cascade_failure", False)
        ]
        cascade_errors = [
            e for e in distributed_errors if e.context.additional_data.get("cascade_failure", False)
        ]

        assert len(root_cause_errors) == 1  # 只有一个根本原因
        assert len(cascade_errors) == 2  # 两个级联失败

        # 验证服务依赖关系
        service_components = [e.context.component for e in distributed_errors]
        assert "service_a" in service_components
        assert "service_b" in service_components
        assert "service_c" in service_components

        # 验证区域和集群信息
        for error in distributed_errors:
            assert error.context.additional_data["region"] == "us-east-1"
            assert error.context.additional_data["cluster"] == "production"

        # 模拟错误关联分析
        error_correlation = {}
        for error in distributed_errors:
            service_name = error.context.additional_data["service_name"]
            error_correlation[service_name] = {
                "timestamp": error.context.timestamp,
                "error_type": type(error.exception).__name__,
                "is_cascade": error.context.additional_data.get("cascade_failure", False),
                "dependencies": error.context.additional_data.get("dependency", []),
                "root_cause": error.context.additional_data.get("root_cause"),
            }

        # 验证错误关联分析结果
        assert "user_service" in error_correlation
        assert "order_service" in error_correlation
        assert "notification_service" in error_correlation

        # 验证级联失败检测
        cascade_services = [name for name, info in error_correlation.items() if info["is_cascade"]]
        assert len(cascade_services) == 2
        assert "order_service" in cascade_services
        assert "notification_service" in cascade_services

        print("分布式错误处理测试通过")


if __name__ == "__main__":
    print("错误处理和异常管理集成测试模块")
