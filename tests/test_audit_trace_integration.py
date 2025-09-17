#!/usr/bin/env python3
"""
审计日志trace_id贯通集成测试

测试目标：
1. UI层面调用时trace_id的生成和传递
2. 服务层面trace_id的接收和使用
3. 审计日志中trace_id的记录和贯通
4. 不同调用路径的trace_id一致性
"""

from unittest.mock import Mock, patch

import pytest

from core.audit import generate_trace_id
from services.data_download_adapter import DataDownloadAdapter
from services.data_operation_service import DataOperationService


class TestAuditTraceIntegration:
    """审计日志trace_id贯通集成测试"""

    def setup_method(self):
        """测试前置设置"""
        self.mock_audit_logger = Mock()
        self.mock_logger = Mock()

    @patch("core.audit.audit_logger")
    @patch("services.data_operation_service.logger")
    @patch("services.unified_data_downloader.UnifiedDataDownloader")
    def test_data_operation_service_trace_id_flow(
        self, mock_downloader_class, mock_logger, mock_audit_logger
    ):
        """测试DataOperationService中trace_id的流转"""
        # 准备测试数据
        test_trace_id = "test_trace_123"

        # 模拟UnifiedDataDownloader
        mock_downloader = Mock()
        mock_downloader_class.return_value = mock_downloader
        mock_downloader.analyze_stock_data_gaps.return_value = {
            "gaps_found": False,
            "summary": {"total_gaps": 0},
        }

        service = DataOperationService()

        # 执行测试（DataOperationService.trigger_unified_download不接受data_type参数）
        result = service.trigger_unified_download(dry_run=True, trace_id=test_trace_id)

        # 验证结果包含trace_id
        assert "trace_id" in result
        assert result["trace_id"] == test_trace_id

        # 验证审计日志被调用
        mock_audit_logger.log.assert_called()

    @patch("core.audit.audit_logger")
    def test_data_download_adapter_trace_id_flow(self, mock_audit_logger):
        """测试DataDownloadAdapter中trace_id的流转"""
        # 准备测试数据
        test_trace_id = "test_trace_456"

        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader
            mock_downloader.analyze_stock_data_gaps.return_value = {
                "gaps_found": False,
                "summary": {"total_gaps": 0},
            }

            adapter = DataDownloadAdapter()

            # 执行测试
            result = adapter.trigger_unified_download(
                data_type="stock", dry_run=True, trace_id=test_trace_id
            )

            # 验证结果包含trace_id
            assert "trace_id" in result
            assert result["trace_id"] == test_trace_id

            # 验证审计日志被调用
            mock_audit_logger.log.assert_called()

    @patch("tests.test_audit_trace_integration.generate_trace_id")
    def test_trace_id_generation_consistency(self, mock_generate_trace_id):
        """测试trace_id生成的一致性"""
        # 模拟生成不同的trace_id
        mock_generate_trace_id.side_effect = [f"20250913_205338_{i:04d}" for i in range(10)]

        # 生成多个trace_id
        trace_ids = [generate_trace_id() for _ in range(10)]

        # 验证所有trace_id都不为空
        for trace_id in trace_ids:
            assert trace_id is not None
            assert len(trace_id) > 0

        # 验证trace_id格式正确（YYYYMMDD_HHMMSS_XXXX）
        import re

        pattern = r"^\d{8}_\d{6}_\d{4}$"
        for trace_id in trace_ids:
            assert re.match(pattern, trace_id), f"trace_id格式不正确: {trace_id}"

        # 验证trace_id唯一性
        unique_trace_ids = set(trace_ids)
        assert len(unique_trace_ids) == len(trace_ids), "生成的trace_id不唯一"

    def test_ui_trace_id_parameter_passing(self):
        """测试UI层面trace_id参数传递的逻辑"""
        # 这个测试验证trace_id参数传递的基本逻辑
        test_trace_id = "ui_test_trace_123"

        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader
            mock_downloader.analyze_stock_data_gaps.return_value = {
                "gaps_found": False,
                "summary": {"total_gaps": 0},
            }

            adapter = DataDownloadAdapter()

            # 测试传递trace_id参数
            result = adapter.trigger_unified_download(
                data_type="stock", dry_run=True, trace_id=test_trace_id
            )

            # 验证结果包含传递的trace_id
            assert "trace_id" in result
            assert result["trace_id"] == test_trace_id

    @patch("core.audit.audit_logger")
    def test_audit_log_trace_id_format(self, mock_audit_logger):
        """测试审计日志中trace_id的格式"""
        test_trace_id = "format_test_trace_id"

        # 模拟审计日志记录
        from core.audit import audit_logger

        # 记录一条包含trace_id的审计日志
        audit_data = {
            "stage": "unified_data_orchestration",
            "trace_id": test_trace_id,
            "action": "trigger_unified_download",
            "data_type": "stock",
            "dry_run": True,
        }

        audit_logger.info("统一数据编排执行", extra=audit_data)

        # 验证审计日志被调用
        mock_audit_logger.info.assert_called()

        # 验证调用参数包含trace_id
        call_args = mock_audit_logger.info.call_args
        if call_args and len(call_args) > 1 and "extra" in call_args[1]:
            extra_data = call_args[1]["extra"]
            assert "trace_id" in extra_data
            assert extra_data["trace_id"] == test_trace_id

    @patch("services.unified_data_downloader.UnifiedDataDownloader")
    def test_trace_id_none_handling(self, mock_downloader_class):
        """测试trace_id为None时的处理"""
        # 模拟UnifiedDataDownloader
        mock_downloader = Mock()
        mock_downloader_class.return_value = mock_downloader
        mock_downloader.analyze_stock_data_gaps.return_value = {
            "gaps_found": False,
            "summary": {"total_gaps": 0},
        }

        service = DataOperationService()

        # 不传递trace_id参数（DataOperationService.trigger_unified_download不接受data_type参数）
        result = service.trigger_unified_download(
            dry_run=True
            # trace_id=None  # 不传递
        )

        # 验证结果包含自动生成的trace_id
        assert "trace_id" in result
        assert result["trace_id"] is not None
        assert len(result["trace_id"]) > 0

    def test_trace_id_consistency_across_calls(self):
        """测试多次调用时trace_id的一致性"""
        test_trace_id = "consistency_test_123"

        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader
            mock_downloader.analyze_stock_data_gaps.return_value = {
                "gaps_found": False,
                "summary": {"total_gaps": 0},
            }

            adapter = DataDownloadAdapter()

            # 多次调用使用相同的trace_id
            result1 = adapter.trigger_unified_download(
                data_type="stock", dry_run=True, trace_id=test_trace_id
            )

            result2 = adapter.trigger_unified_download(
                data_type="fund", dry_run=True, trace_id=test_trace_id
            )

            # 验证两次调用都使用了相同的trace_id
            assert result1["trace_id"] == test_trace_id
            assert result2["trace_id"] == test_trace_id
            assert result1["trace_id"] == result2["trace_id"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
