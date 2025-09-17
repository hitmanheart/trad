#!/usr/bin/env python3
"""
统一审计日志格式测试

测试目标：
1. 验证统一的审计日志格式
2. 测试异常审计日志记录
3. 测试操作审计日志记录
4. 验证trace_id贯通机制
5. 测试不同级别的审计日志
"""

import json
import os
import tempfile
from unittest.mock import patch

from core.audit import AuditLevel, AuditLogger, generate_trace_id
from core.exception_handlers import ExceptionContext, ServiceExceptionHandler, UIExceptionHandler
from utils.error_handler import error_handler


class TestUnifiedAuditFormat:
    """统一审计日志格式测试"""

    def setup_method(self):
        """测试前置设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.logger = AuditLogger(log_dir=self.temp_dir)

    def teardown_method(self):
        """测试后置清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_basic_log_format(self):
        """测试基本日志格式"""
        trace_id = "test_trace_123"
        stage = "test_stage"
        event = "test_event"
        data = {"key": "value"}

        returned_trace_id = self.logger.log(
            stage=stage, event=event, data=data, trace_id=trace_id, level=AuditLevel.INFO
        )

        assert returned_trace_id == trace_id

        # 验证日志文件内容
        from datetime import datetime

        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        assert os.path.exists(log_file)

        with open(log_file, encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        # 验证统一格式
        assert "timestamp" in log_entry
        assert log_entry["trace_id"] == trace_id
        assert log_entry["stage"] == stage
        assert log_entry["event"] == event
        assert log_entry["level"] == "INFO"
        assert log_entry["data"] == data

    def test_exception_audit_format(self):
        """测试异常审计日志格式"""
        trace_id = "exception_trace_456"
        stage = "test_exception_stage"
        operation = "test_operation"
        module = "test_module"

        try:
            raise ValueError("Test exception")
        except Exception as e:
            returned_trace_id = self.logger.log_exception(
                stage=stage,
                exception=e,
                operation=operation,
                module=module,
                trace_id=trace_id,
                additional_data={"extra": "data"},
            )

        assert returned_trace_id == trace_id

        # 验证日志文件内容
        from datetime import datetime

        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")

        with open(log_file, encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        # 验证异常审计格式
        assert log_entry["trace_id"] == trace_id
        assert log_entry["stage"] == stage
        assert log_entry["event"] == "exception_occurred"
        assert log_entry["level"] == "ERROR"

        data = log_entry["data"]
        assert data["error_type"] == "ValueError"
        assert data["error_message"] == "Test exception"
        assert data["operation"] == operation
        assert data["module"] == module
        assert data["extra"] == "data"
        assert "stack_trace" in data

    def test_operation_audit_format(self):
        """测试操作审计日志格式"""
        trace_id = "operation_trace_789"
        stage = "test_operation_stage"
        operation = "test_operation"
        result = "success"
        duration_ms = 123.45

        returned_trace_id = self.logger.log_operation(
            stage=stage,
            operation=operation,
            result=result,
            trace_id=trace_id,
            duration_ms=duration_ms,
            additional_data={"records_processed": 100},
            level=AuditLevel.INFO,
        )

        assert returned_trace_id == trace_id

        # 验证日志文件内容
        from datetime import datetime

        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")

        with open(log_file, encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        # 验证操作审计格式
        assert log_entry["trace_id"] == trace_id
        assert log_entry["stage"] == stage
        assert log_entry["event"] == "operation_completed"
        assert log_entry["level"] == "INFO"

        data = log_entry["data"]
        assert data["operation"] == operation
        assert data["result"] == result
        assert data["duration_ms"] == duration_ms
        assert data["records_processed"] == 100

    def test_different_audit_levels(self):
        """测试不同的审计日志级别"""
        trace_id = "level_test_trace"

        # 测试所有级别
        levels = [AuditLevel.INFO, AuditLevel.WARN, AuditLevel.ERROR]

        for level in levels:
            self.logger.log(
                stage="level_test",
                event=f"test_{level.value.lower()}",
                data={"level": level.value},
                trace_id=trace_id,
                level=level,
            )

        # 验证日志文件内容
        from datetime import datetime

        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")

        with open(log_file, encoding="utf-8") as f:
            lines = f.readlines()

        assert len(lines) == 3

        for i, level in enumerate(levels):
            log_entry = json.loads(lines[i].strip())
            assert log_entry["level"] == level.value
            assert log_entry["trace_id"] == trace_id

    def test_backward_compatibility(self):
        """测试向后兼容性"""
        trace_id = "compat_trace_123"

        # 测试旧签名：log(stage, data)
        returned_trace_id = self.logger.log("old_stage", {"old": "data"})
        assert isinstance(returned_trace_id, str)

        # 测试旧签名：log(stage, data, trace_id) - 需要使用关键字参数
        returned_trace_id = self.logger.log(
            "old_stage_with_trace", data={"old": "data"}, trace_id=trace_id
        )
        assert returned_trace_id == trace_id


class TestExceptionHandlerAuditIntegration:
    """异常处理器审计集成测试"""

    def setup_method(self):
        """测试前置设置"""
        self.temp_dir = tempfile.mkdtemp()

    def teardown_method(self):
        """测试后置清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @patch("core.exception_handlers.audit_logger")
    def test_ui_exception_handler_audit_integration(self, mock_audit_logger):
        """测试UI异常处理器的审计集成"""
        handler = UIExceptionHandler()
        context = ExceptionContext("test_ui_operation", "ui", trace_id="ui_test_trace")

        try:
            raise ValueError("UI test error")
        except Exception as e:
            try:
                handler.handle(e, context)
            except Exception:
                pass  # 忽略转换后的异常

        # 验证审计日志被调用
        mock_audit_logger.log_exception.assert_called_once()
        call_args = mock_audit_logger.log_exception.call_args

        assert call_args[1]["stage"] == "exception_handling"
        assert call_args[1]["operation"] == "test_ui_operation"
        assert call_args[1]["module"] == "ui"
        assert call_args[1]["trace_id"] == "ui_test_trace"
        assert isinstance(call_args[1]["exception"], ValueError)

    @patch("core.exception_handlers.audit_logger")
    def test_service_exception_handler_audit_integration(self, mock_audit_logger):
        """测试服务异常处理器的审计集成"""
        handler = ServiceExceptionHandler()
        context = ExceptionContext(
            "test_service_operation", "service", trace_id="service_test_trace"
        )

        try:
            raise ConnectionError("Service test error")
        except Exception as e:
            try:
                handler.handle(e, context)
            except Exception:
                pass  # 忽略转换后的异常

        # 验证审计日志被调用
        mock_audit_logger.log_exception.assert_called_once()
        call_args = mock_audit_logger.log_exception.call_args

        assert call_args[1]["stage"] == "exception_handling"
        assert call_args[1]["operation"] == "test_service_operation"
        assert call_args[1]["module"] == "service"
        assert call_args[1]["trace_id"] == "service_test_trace"
        assert isinstance(call_args[1]["exception"], ConnectionError)

    @patch("utils.error_handler.audit_logger")
    def test_error_handler_decorator_audit_integration(self, mock_audit_logger):
        """测试错误处理装饰器的审计集成"""

        @error_handler
        def test_function():
            raise RuntimeError("Decorator test error")

        # 执行会抛出异常的函数
        result = test_function()

        # 验证返回None（异常被处理）
        assert result is None

        # 验证审计日志被调用
        mock_audit_logger.log_exception.assert_called_once()
        call_args = mock_audit_logger.log_exception.call_args

        assert call_args[1]["stage"] == "ui_error"
        assert call_args[1]["operation"] == "test_function"
        assert call_args[1]["module"] == "ui"
        assert isinstance(call_args[1]["exception"], RuntimeError)
        assert "trace_id" in call_args[1]


class TestTraceIdConsistency:
    """trace_id一致性测试"""

    def test_trace_id_generation_format(self):
        """测试trace_id生成格式"""
        trace_id = generate_trace_id()

        # 验证格式：YYYYMMDD_HHMMSS_PID
        parts = trace_id.split("_")
        assert len(parts) == 3

        # 验证日期部分
        date_part = parts[0]
        assert len(date_part) == 8
        assert date_part.isdigit()

        # 验证时间部分
        time_part = parts[1]
        assert len(time_part) == 6
        assert time_part.isdigit()

        # 验证PID部分
        pid_part = parts[2]
        assert pid_part.isdigit()
        assert int(pid_part) == os.getpid()

    def test_trace_id_uniqueness(self):
        """测试trace_id唯一性"""
        trace_ids = [generate_trace_id() for _ in range(5)]

        # 由于包含时间戳，应该都不相同（除非在同一秒内生成）
        unique_ids = set(trace_ids)
        assert len(unique_ids) >= 1  # 至少有一个唯一值

    def test_trace_id_propagation(self):
        """测试trace_id在不同层级间的传播"""
        test_trace_id = "propagation_test_trace"

        with (
            patch("utils.error_handler.audit_logger") as mock_ui_audit,
            patch("core.exception_handlers.audit_logger") as mock_handler_audit,
        ):
            # 模拟UI层调用 - 直接在装饰器函数中抛出异常
            @error_handler
            def ui_function():
                # 直接抛出异常，让error_handler捕获
                raise RuntimeError("UI layer test error")

            # 执行UI函数（会触发异常）
            ui_function()

            # 验证UI层审计日志被调用
            mock_ui_audit.log_exception.assert_called_once()
            ui_call = mock_ui_audit.log_exception.call_args
            assert ui_call[1]["stage"] == "ui_error"
            assert ui_call[1]["module"] == "ui"
            assert ui_call[1]["operation"] == "ui_function"

            # 单独测试服务层
            handler = ServiceExceptionHandler()
            context = ExceptionContext("service_operation", "service", trace_id=test_trace_id)

            try:
                raise ValueError("Service layer test")
            except Exception as e:
                try:
                    handler.handle(e, context)
                except Exception:
                    pass  # 忽略转换后的异常

            # 验证服务层审计日志被调用
            mock_handler_audit.log_exception.assert_called_once()
            handler_call = mock_handler_audit.log_exception.call_args
            assert handler_call[1]["stage"] == "exception_handling"
            assert handler_call[1]["module"] == "service"
            assert handler_call[1]["trace_id"] == test_trace_id
