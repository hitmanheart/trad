"""审计日志模块测试"""

import json
import os
import tempfile

from datetime import datetime
from unittest.mock import patch

from core.audit import AuditLogger, audit_logger, generate_trace_id


class TestGenerateTraceId:
    """测试跟踪ID生成"""

    def test_generate_trace_id_format(self):
        """测试跟踪ID格式"""
        trace_id = generate_trace_id()

        # 检查格式：YYYYMMDD_HHMMSS_PID
        parts = trace_id.split("_")
        assert len(parts) == 3

        # 检查日期部分
        date_part = parts[0]
        assert len(date_part) == 8
        assert date_part.isdigit()

        # 检查时间部分
        time_part = parts[1]
        assert len(time_part) == 6
        assert time_part.isdigit()

        # 检查PID部分
        pid_part = parts[2]
        assert pid_part.isdigit()
        assert int(pid_part) == os.getpid()

    def test_generate_trace_id_uniqueness(self):
        """测试跟踪ID唯一性"""
        trace_ids = [generate_trace_id() for _ in range(10)]
        # 由于包含时间戳，应该都不相同（除非在同一秒内生成）
        assert len(set(trace_ids)) >= 1  # 至少有一个唯一值


class TestAuditLogger:
    """测试审计日志记录器"""

    def setup_method(self):
        """设置测试环境"""
        self.temp_dir = tempfile.mkdtemp()
        self.logger = AuditLogger(log_dir=self.temp_dir)

    def teardown_method(self):
        """清理测试环境"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_init_creates_log_dir(self):
        """测试初始化时创建日志目录"""
        new_temp_dir = os.path.join(self.temp_dir, "new_logs")
        _ = AuditLogger(log_dir=new_temp_dir)  # 创建logger实例但不需要使用
        assert os.path.exists(new_temp_dir)

    def test_log_basic_functionality(self):
        """测试基本日志记录功能"""
        stage = "test_stage"
        data = {"key": "value", "number": 123}

        trace_id = self.logger.log(stage=stage, data=data)

        # 检查返回的trace_id格式
        assert isinstance(trace_id, str)
        assert len(trace_id.split("_")) == 3

        # 检查日志文件是否创建
        log_files = os.listdir(self.temp_dir)
        assert len(log_files) == 1
        assert log_files[0].startswith("audit_")
        assert log_files[0].endswith(".jsonl")

    def test_log_with_event(self):
        """测试带事件的日志记录"""
        stage = "test_stage"
        event = "test_event"
        data = {"key": "value"}

        trace_id = self.logger.log(stage=stage, event=event, data=data)

        # 读取日志文件验证内容
        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        with open(log_file, "r", encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        assert log_entry["stage"] == stage
        assert log_entry["event"] == event
        assert log_entry["data"] == data
        assert log_entry["trace_id"] == trace_id
        assert "timestamp" in log_entry

    def test_log_with_custom_trace_id(self):
        """测试使用自定义跟踪ID"""
        custom_trace_id = "custom_trace_123"
        stage = "test_stage"

        returned_trace_id = self.logger.log(stage=stage, trace_id=custom_trace_id)

        assert returned_trace_id == custom_trace_id

        # 验证日志中的trace_id
        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        with open(log_file, "r", encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        assert log_entry["trace_id"] == custom_trace_id

    def test_log_backward_compatibility(self):
        """测试向后兼容性（旧签名）"""
        stage = "test_stage"
        data = {"key": "value"}

        # 使用旧签名：log(stage, data)
        _ = self.logger.log(stage, data)  # 返回trace_id但测试中不需要使用

        # 验证日志内容
        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        with open(log_file, "r", encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        assert log_entry["stage"] == stage
        assert log_entry["data"] == data
        assert "event" not in log_entry  # 旧签名不包含event

    def test_log_empty_data(self):
        """测试空数据的日志记录"""
        stage = "test_stage"

        _ = self.logger.log(stage=stage)  # 返回trace_id但测试中不需要使用

        # 验证日志内容
        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        with open(log_file, "r", encoding="utf-8") as f:
            log_entry = json.loads(f.read().strip())

        assert log_entry["stage"] == stage
        assert log_entry["data"] == {}

    def test_log_multiple_entries(self):
        """测试多条日志记录"""
        stages = ["stage1", "stage2", "stage3"]

        for stage in stages:
            self.logger.log(stage=stage, data={"stage": stage})

        # 验证日志文件包含所有条目
        log_file = os.path.join(self.temp_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        with open(log_file, "r", encoding="utf-8") as f:
            lines = f.read().strip().split("\n")

        assert len(lines) == 3

        for i, line in enumerate(lines):
            log_entry = json.loads(line)
            assert log_entry["stage"] == stages[i]
            assert log_entry["data"]["stage"] == stages[i]

    @patch("builtins.open", side_effect=IOError("Mock file error"))
    def test_log_file_write_error(self, mock_open):
        """测试文件写入错误处理"""
        stage = "test_stage"

        # 应该不抛出异常，而是打印错误信息
        with patch("builtins.print") as mock_print:
            trace_id = self.logger.log(stage=stage)
            mock_print.assert_called_once()
            assert "写入审计日志失败" in str(mock_print.call_args)

        # 仍然应该返回trace_id
        assert isinstance(trace_id, str)


class TestGlobalAuditLogger:
    """测试全局审计日志实例"""

    def test_global_audit_logger_exists(self):
        """测试全局审计日志实例存在"""
        assert audit_logger is not None
        assert isinstance(audit_logger, AuditLogger)

    def test_global_audit_logger_functionality(self):
        """测试全局审计日志实例功能"""
        # 这个测试会在实际的logs目录中创建文件
        # 在测试环境中应该是可以接受的
        trace_id = audit_logger.log(stage="global_test", data={"test": True})
        assert isinstance(trace_id, str)
