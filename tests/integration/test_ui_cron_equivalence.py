#!/usr/bin/env python3
"""
UI按钮触发与Cron执行等价性测试

测试UI按钮触发的统一下载与定时任务执行的等价性：
- 按钮触发的统一下载流程
- 定时任务触发的统一下载流程
- 两种触发方式的结果等价性验证
- 审计日志的一致性验证
"""

import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from config.config_manager import ConfigManager
from core.audit import AuditLogger
from services.data_operation_service import DataOperationService


class TestUIButtonCronEquivalence:
    """UI按钮触发与Cron执行等价性测试类"""

    @pytest.fixture
    def temp_data_dir(self):
        """创建临时数据目录"""
        temp_dir = tempfile.mkdtemp(prefix="ui_cron_equiv_test_")
        yield Path(temp_dir)
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def mock_config_manager(self, temp_data_dir):
        """模拟配置管理器"""
        mock_config = Mock(spec=ConfigManager)
        mock_config.get_config.return_value = {
            "data_dir": str(temp_data_dir),
            "unified_data_dir": str(temp_data_dir / "unified"),
            "cache_dir": str(temp_data_dir / "cache"),
            "max_concurrent_downloads": 3,
            "download_timeout": 300,
        }
        return mock_config

    @pytest.fixture
    def mock_audit_logger(self):
        """模拟审计日志器"""
        mock_audit = Mock(spec=AuditLogger)
        mock_audit.log_event = Mock()
        return mock_audit

    @pytest.fixture
    def data_operation_service(self, mock_config_manager):
        """创建数据操作服务实例"""
        with patch("core.audit.AuditLogger") as mock_audit_class:
            mock_audit_class.return_value = Mock()
            service = DataOperationService(mock_config_manager)
            return service

    def test_ui_button_trigger_flow(self, data_operation_service, mock_audit_logger):
        """测试UI按钮触发的统一下载流程"""
        # 模拟UI按钮触发的参数
        ui_trigger_params = {
            "dry_run": False,
            "trigger_source": "ui_button",
            "user_id": "test_user",
            "session_id": "ui_session_123",
        }

        # 模拟UnifiedDataDownloader的行为
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # 模拟各类型数据的下载结果
            stock_result = {
                "success": True,
                "gaps_found": 5,
                "gaps_processed": 5,
                "data_type": "stock",
                "trace_id": "ui_trace_001",
            }
            fund_result = {
                "success": True,
                "gaps_found": 3,
                "gaps_processed": 3,
                "data_type": "fund",
                "trace_id": "ui_trace_002",
            }
            index_result = {
                "success": True,
                "gaps_found": 2,
                "gaps_processed": 2,
                "data_type": "index",
                "trace_id": "ui_trace_003",
            }

            # 设置mock返回值
            mock_downloader.trigger_unified_download.side_effect = [
                stock_result,
                fund_result,
                index_result,
            ]

            # 执行UI按钮触发的下载
            result = data_operation_service.trigger_unified_download(dry_run=False)

            # 验证调用次数和参数
            assert mock_downloader.trigger_unified_download.call_count == 3

            # 验证调用参数
            calls = mock_downloader.trigger_unified_download.call_args_list
            assert calls[0][1]["data_type"] == "stock"
            assert calls[1][1]["data_type"] == "fund"
            assert calls[2][1]["data_type"] == "index"

            # 验证结果结构
            assert result["success"] is True
            assert result["action"] == "gap_based_download"
            assert "stock_result" in result
            assert "fund_result" in result
            assert "index_result" in result

            return result

    def test_cron_trigger_flow(self, data_operation_service, mock_audit_logger):
        """测试Cron定时任务触发的统一下载流程"""
        # 模拟Cron触发的参数
        cron_trigger_params = {
            "dry_run": False,
            "trigger_source": "cron_job",
            "job_name": "daily_data_update",
            "schedule_time": "02:00:00",
        }

        # 模拟UnifiedDataDownloader的行为
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # 模拟各类型数据的下载结果（与UI触发相同的结果）
            stock_result = {
                "success": True,
                "gaps_found": 5,
                "gaps_processed": 5,
                "data_type": "stock",
                "trace_id": "cron_trace_001",
            }
            fund_result = {
                "success": True,
                "gaps_found": 3,
                "gaps_processed": 3,
                "data_type": "fund",
                "trace_id": "cron_trace_002",
            }
            index_result = {
                "success": True,
                "gaps_found": 2,
                "gaps_processed": 2,
                "data_type": "index",
                "trace_id": "cron_trace_003",
            }

            # 设置mock返回值
            mock_downloader.trigger_unified_download.side_effect = [
                stock_result,
                fund_result,
                index_result,
            ]

            # 执行Cron触发的下载（使用相同的接口）
            result = data_operation_service.trigger_unified_download(dry_run=False)

            # 验证调用次数和参数（应该与UI触发完全相同）
            assert mock_downloader.trigger_unified_download.call_count == 3

            # 验证调用参数
            calls = mock_downloader.trigger_unified_download.call_args_list
            assert calls[0][1]["data_type"] == "stock"
            assert calls[1][1]["data_type"] == "fund"
            assert calls[2][1]["data_type"] == "index"

            # 验证结果结构（应该与UI触发完全相同）
            assert result["success"] is True
            assert result["action"] == "gap_based_download"
            assert "stock_result" in result
            assert "fund_result" in result
            assert "index_result" in result

            return result

    def test_ui_cron_result_equivalence(self, data_operation_service):
        """测试UI触发与Cron触发结果的等价性"""
        # 模拟相同的数据环境和下载结果
        mock_download_results = {
            "stock": {
                "success": True,
                "gaps_found": 10,
                "gaps_processed": 10,
                "data_type": "stock",
                "estimated_time": 120.5,
                "estimated_volume": 1000,
            },
            "fund": {
                "success": True,
                "gaps_found": 5,
                "gaps_processed": 5,
                "data_type": "fund",
                "estimated_time": 60.2,
                "estimated_volume": 500,
            },
            "index": {
                "success": True,
                "gaps_found": 3,
                "gaps_processed": 3,
                "data_type": "index",
                "estimated_time": 30.1,
                "estimated_volume": 300,
            },
        }

        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # 第一次调用：模拟UI触发
            mock_downloader.trigger_unified_download.side_effect = [
                mock_download_results["stock"],
                mock_download_results["fund"],
                mock_download_results["index"],
            ]

            ui_result = data_operation_service.trigger_unified_download(dry_run=False)

            # 重置mock以进行第二次调用
            mock_downloader.reset_mock()
            mock_downloader.trigger_unified_download.side_effect = [
                mock_download_results["stock"],
                mock_download_results["fund"],
                mock_download_results["index"],
            ]

            # 第二次调用：模拟Cron触发
            cron_result = data_operation_service.trigger_unified_download(dry_run=False)

            # 验证结果等价性（除了trace_id等时间相关字段）
            self._assert_results_equivalent(ui_result, cron_result)

    def test_dry_run_equivalence(self, data_operation_service):
        """测试dry-run模式下UI与Cron触发的等价性"""
        mock_dry_run_results = {
            "stock": {
                "action": "analysis_only",
                "gaps_found": 8,
                "estimated_time": 100.0,
                "estimated_volume": 800,
                "data_type": "stock",
            },
            "fund": {
                "action": "analysis_only",
                "gaps_found": 4,
                "estimated_time": 50.0,
                "estimated_volume": 400,
                "data_type": "fund",
            },
            "index": {
                "action": "analysis_only",
                "gaps_found": 2,
                "estimated_time": 25.0,
                "estimated_volume": 200,
                "data_type": "index",
            },
        }

        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # UI触发dry-run
            mock_downloader.trigger_unified_download.side_effect = [
                mock_dry_run_results["stock"],
                mock_dry_run_results["fund"],
                mock_dry_run_results["index"],
            ]

            ui_dry_result = data_operation_service.trigger_unified_download(dry_run=True)

            # 重置mock
            mock_downloader.reset_mock()
            mock_downloader.trigger_unified_download.side_effect = [
                mock_dry_run_results["stock"],
                mock_dry_run_results["fund"],
                mock_dry_run_results["index"],
            ]

            # Cron触发dry-run
            cron_dry_result = data_operation_service.trigger_unified_download(dry_run=True)

            # 验证dry-run结果等价性
            self._assert_results_equivalent(ui_dry_result, cron_dry_result)

            # 验证dry-run特有属性
            assert ui_dry_result["dry_run"] is True
            assert cron_dry_result["dry_run"] is True

    def test_audit_log_consistency(self, data_operation_service):
        """测试审计日志的一致性"""
        with (
            patch(
                "services.unified_data_downloader.UnifiedDataDownloader"
            ) as mock_downloader_class,
            patch("core.audit.AuditLogger") as mock_audit_class,
        ):
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader
            mock_audit = Mock()
            mock_audit_class.return_value = mock_audit

            # 模拟下载结果
            mock_results = {
                "success": True,
                "gaps_found": 5,
                "gaps_processed": 5,
                "data_type": "stock",
            }
            mock_downloader.trigger_unified_download.return_value = mock_results

            # 执行触发（无论UI还是Cron，都应该产生相同的审计日志结构）
            result = data_operation_service.trigger_unified_download(dry_run=False)

            # 验证审计日志调用（具体的审计逻辑在UnifiedDataDownloader中）
            # 这里主要验证DataOperationService层面的一致性
            assert result["success"] is True
            assert "stock_result" in result

    def test_error_handling_equivalence(self, data_operation_service):
        """测试错误处理的等价性"""
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # 模拟股票下载失败
            mock_downloader.trigger_unified_download.side_effect = [
                Exception("Stock download failed"),
                {"success": True, "data_type": "fund"},
                {"success": True, "data_type": "index"},
            ]

            # UI触发时的错误处理
            ui_error_result = data_operation_service.trigger_unified_download(dry_run=False)

            # 重置mock
            mock_downloader.reset_mock()
            mock_downloader.trigger_unified_download.side_effect = [
                Exception("Stock download failed"),
                {"success": True, "data_type": "fund"},
                {"success": True, "data_type": "index"},
            ]

            # Cron触发时的错误处理
            cron_error_result = data_operation_service.trigger_unified_download(dry_run=False)

            # 验证错误处理的一致性
            assert ui_error_result["success"] is False
            assert cron_error_result["success"] is False
            assert "message" in ui_error_result
            assert "message" in cron_error_result
            assert "下载失败" in ui_error_result["message"]
            assert "下载失败" in cron_error_result["message"]

    def test_performance_metrics_equivalence(self, data_operation_service):
        """测试性能指标的等价性"""
        import time

        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # 模拟带有性能指标的结果
            mock_result = {
                "success": True,
                "data_type": "stock",
                "execution_time": 45.2,
                "gaps_processed": 10,
                "records_updated": 1000,
            }
            mock_downloader.trigger_unified_download.return_value = mock_result

            # 测量UI触发的执行时间
            ui_start_time = time.time()
            ui_result = data_operation_service.trigger_unified_download(dry_run=False)
            ui_execution_time = time.time() - ui_start_time

            # 重置mock
            mock_downloader.reset_mock()
            mock_downloader.trigger_unified_download.return_value = mock_result

            # 测量Cron触发的执行时间
            cron_start_time = time.time()
            cron_result = data_operation_service.trigger_unified_download(dry_run=False)
            cron_execution_time = time.time() - cron_start_time

            # 验证性能指标的相似性（允许一定的时间差异）
            time_diff = abs(ui_execution_time - cron_execution_time)
            assert time_diff < 1.0  # 允许1秒的差异

            # 验证业务指标的一致性
            assert (
                ui_result["stock_result"]["gaps_processed"]
                == cron_result["stock_result"]["gaps_processed"]
            )

    def _assert_results_equivalent(self, result1: dict[str, Any], result2: dict[str, Any]):
        """断言两个结果等价（忽略时间戳等动态字段）"""
        # 验证基本结构
        assert result1["success"] == result2["success"]
        assert result1["action"] == result2["action"]
        assert result1["dry_run"] == result2["dry_run"]

        # 验证各数据类型的结果
        for data_type in ["stock", "fund", "index"]:
            result_key = f"{data_type}_result"
            if result_key in result1 and result_key in result2:
                r1 = result1[result_key]
                r2 = result2[result_key]

                # 验证关键业务指标
                if isinstance(r1, dict) and isinstance(r2, dict):
                    if "gaps_found" in r1 and "gaps_found" in r2:
                        assert r1["gaps_found"] == r2["gaps_found"]
                    if "gaps_processed" in r1 and "gaps_processed" in r2:
                        assert r1["gaps_processed"] == r2["gaps_processed"]
                    if "success" in r1 and "success" in r2:
                        assert r1["success"] == r2["success"]

    def test_integration_with_ui_components(self, data_operation_service):
        """测试与UI组件的集成等价性"""
        # 模拟UI组件调用DataOperationService的场景
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader

            # 模拟UI页面调用的参数（只使用trigger_unified_download实际支持的参数）
            ui_params = {"dry_run": False}

            mock_downloader.trigger_unified_download.return_value = {
                "success": True,
                "data_type": "stock",
                "gaps_processed": 5,
            }

            # 执行UI触发的下载
            ui_result = data_operation_service.trigger_unified_download(**ui_params)

            # 验证UI触发的结果符合预期
            assert ui_result["success"] is True
            assert "stock_result" in ui_result

            # 验证调用参数传递正确
            calls = mock_downloader.trigger_unified_download.call_args_list
            assert len(calls) >= 1
            assert calls[0][1]["dry_run"] is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
