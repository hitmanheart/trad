"""CatalogRefreshService单元测试

测试数据目录刷新服务的核心功能：
- 服务启动和停止
- 各种刷新周期任务
- 任务调度和执行
- 错误处理和重试机制
- 降级模式和恢复
"""

import time

from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from config.path_manager import PathManager
from core.data.catalog_refresh_service import (
    CatalogRefreshService,
    RefreshCycleType,
    RefreshMetrics,
    RefreshStatus,
    RefreshTask,
)
from core.data.catalog_service import CatalogEntry, CatalogSnapshot


class TestCatalogRefreshService:
    """CatalogRefreshService测试类"""

    @pytest.fixture
    def mock_catalog_service(self):
        """模拟CatalogService"""
        mock_service = Mock()

        # 模拟快照
        mock_snapshot = Mock(spec=CatalogSnapshot)
        mock_snapshot.digest = "test_digest_123"
        mock_snapshot.snapshot_digest = "test_digest_123"  # 添加snapshot_digest属性
        mock_snapshot.entries = {
            "stock_daily/000001.SZ.csv": Mock(spec=CatalogEntry),
            "fund_nav/000001.OF.csv": Mock(spec=CatalogEntry),
        }

        mock_service.get_current_snapshot.return_value = mock_snapshot
        mock_service.build_snapshot.return_value = mock_snapshot
        mock_service.refresh_snapshot.return_value = mock_snapshot

        return mock_service

    @pytest.fixture
    def mock_path_manager(self):
        """模拟PathManager"""
        mock_manager = Mock(spec=PathManager)
        mock_manager.get_data_dir.return_value = Path("/app/data/trad_data/unified")
        mock_manager.project_root = Path("/app")
        return mock_manager

    @pytest.fixture
    def refresh_service(self, mock_catalog_service, mock_path_manager):
        """创建CatalogRefreshService实例"""
        with patch("core.data.catalog_refresh_service.CatalogService", return_value=mock_catalog_service), patch(
            "core.data.catalog_refresh_service.PathManager", return_value=mock_path_manager
        ):
            service = CatalogRefreshService()
            return service

    def test_service_initialization(self, refresh_service):
        """测试服务初始化"""
        assert refresh_service is not None
        assert refresh_service._metrics is not None
        assert refresh_service._task_history == []
        assert refresh_service._stop_event is not None
        assert refresh_service.scheduler is not None

    def test_service_start_stop(self, refresh_service):
        """测试服务启动和停止"""
        # 测试启动
        refresh_service.start()
        assert refresh_service.scheduler.running

        # 测试停止
        refresh_service.stop()
        assert not refresh_service.scheduler.running
        assert refresh_service._stop_event.is_set()

    def test_health_check(self, refresh_service):
        """测试健康检查"""
        # 服务未启动时
        assert not refresh_service.health_check()

        # 服务启动后
        refresh_service.start()
        assert refresh_service.health_check()

        refresh_service.stop()

    def test_get_metrics(self, refresh_service):
        """测试获取指标"""
        metrics = refresh_service.get_metrics()
        assert isinstance(metrics, RefreshMetrics)
        assert metrics.total_files_scanned == 0
        assert metrics.files_added == 0
        assert metrics.files_updated == 0
        assert metrics.files_removed == 0

    def test_trigger_cold_start(self, refresh_service, mock_catalog_service):
        """测试触发冷启动"""
        refresh_service.start()

        # 触发冷启动
        task_id = refresh_service.trigger_cold_start()
        assert task_id is not None

        # 等待任务执行
        time.sleep(0.1)

        # 验证调用
        mock_catalog_service.build_snapshot.assert_called_with(force_rebuild=True)

        refresh_service.stop()

    def test_trigger_full_scan(self, refresh_service, mock_catalog_service):
        """测试触发全量扫描"""
        refresh_service.start()

        # 触发全量扫描
        task_id = refresh_service.trigger_full_scan()
        assert task_id is not None

        # 等待任务执行
        time.sleep(0.1)

        # 验证调用
        mock_catalog_service.refresh_snapshot.assert_called_with(force_full=True)

        refresh_service.stop()

    def test_trigger_incremental_refresh(self, refresh_service, mock_catalog_service):
        """测试触发增量刷新"""
        refresh_service.start()

        # 触发增量刷新
        task_id = refresh_service.trigger_incremental_refresh()
        assert task_id is not None

        # 等待任务执行
        time.sleep(0.1)

        # 验证调用
        mock_catalog_service.refresh_snapshot.assert_called_with(force_full=False)

        refresh_service.stop()

    def test_trigger_validation(self, refresh_service):
        """测试触发验证"""
        refresh_service.start()

        # 触发验证
        task_id = refresh_service.trigger_validation()
        assert task_id is not None

        refresh_service.stop()

    def test_trigger_reconciliation(self, refresh_service):
        """测试触发协调修复"""
        refresh_service.start()

        # 触发协调修复
        task_id = refresh_service.trigger_reconciliation()
        assert task_id is not None

        refresh_service.stop()

    def test_get_task_status(self, refresh_service):
        """测试获取任务状态"""
        refresh_service.start()

        # 触发一个任务
        task_id = refresh_service.trigger_incremental_refresh()

        # 获取任务状态
        status = refresh_service.get_task_status(task_id)
        assert status is not None, f"任务状态不应为None，任务ID: {task_id}"
        assert status in ["pending", "running", "completed", "failed", "idle"], f"任务状态异常: {status}"

        refresh_service.stop()

    def test_get_task_history(self, refresh_service):
        """测试获取任务历史"""
        refresh_service.start()

        # 触发几个任务
        refresh_service.trigger_incremental_refresh()
        refresh_service.trigger_validation()

        # 等待任务执行
        time.sleep(0.2)

        # 获取任务历史
        history = refresh_service.get_task_history(limit=10)
        assert len(history) >= 2

        refresh_service.stop()

    def test_task_execution_with_retry(self, refresh_service, mock_catalog_service):
        """测试任务执行和重试机制"""
        # 模拟失败然后成功
        mock_catalog_service.refresh_snapshot.side_effect = [Exception("模拟错误"), Mock(digest="success_digest")]

        refresh_service.start()

        # 创建任务
        task = RefreshTask(task_id="test_retry", cycle_type=RefreshCycleType.INCREMENTAL, max_retries=2)

        # 执行任务
        refresh_service._execute_task(task, refresh_service._perform_incremental_refresh)

        # 验证重试
        assert task.retry_count > 0

        refresh_service.stop()

    def test_degraded_mode(self, refresh_service):
        """测试降级模式"""
        refresh_service.start()

        # 模拟连续失败触发降级模式
        for _ in range(5):
            task = RefreshTask(task_id=f"fail_{_}", cycle_type=RefreshCycleType.INCREMENTAL)
            task.status = RefreshStatus.FAILED
            refresh_service._task_history.append(task)

        # 检查降级模式
        assert refresh_service._check_degraded_mode()

        refresh_service.stop()

    def test_calculate_changes(self, refresh_service):
        """测试变更计算"""
        # 创建模拟快照
        old_snapshot = Mock()
        old_snapshot.entries = {
            "file1.csv": Mock(fingerprint="fp1"),
            "file2.csv": Mock(fingerprint="fp2"),
            "file3.csv": Mock(fingerprint="fp3"),
        }

        new_snapshot = Mock()
        new_snapshot.entries = {
            "file1.csv": Mock(fingerprint="fp1"),  # 未变更
            "file2.csv": Mock(fingerprint="fp2_new"),  # 已更新
            "file4.csv": Mock(fingerprint="fp4"),  # 新增
            # file3.csv 被删除
        }

        # 计算变更
        changes = refresh_service._calculate_changes(old_snapshot, new_snapshot)

        assert changes["added"] == 1  # file4.csv
        assert changes["updated"] == 1  # file2.csv
        assert changes["removed"] == 1  # file3.csv

    def test_schedule_reconciliation(self, refresh_service):
        """测试调度协调修复"""
        refresh_service.start()

        # 调度协调修复
        refresh_service._schedule_reconciliation()

        # 验证任务已调度
        jobs = refresh_service.scheduler.get_jobs()
        reconciliation_jobs = [job for job in jobs if "reconciliation" in job.id]
        assert len(reconciliation_jobs) > 0

        refresh_service.stop()

    @patch("core.data.catalog_refresh_service.Path")
    def test_validation_internal(self, mock_path, refresh_service, mock_catalog_service):
        """测试内部验证逻辑"""
        # 模拟文件路径
        mock_file_path = Mock()
        mock_file_path.exists.return_value = True
        mock_file_path.stat.return_value = Mock(st_size=1000, st_mtime=1234567890)
        mock_path.return_value = mock_file_path

        # 模拟快照条目
        mock_entry = Mock()
        mock_entry.file_path = "/test/file.csv"
        mock_entry.file_size = 1000
        mock_entry.mtime = 1234567890

        mock_snapshot = Mock()
        mock_snapshot.entries = {"test_file": mock_entry}
        mock_catalog_service.get_current_snapshot.return_value = mock_snapshot

        # 创建任务
        task = RefreshTask(task_id="test_validation", cycle_type=RefreshCycleType.VALIDATION)

        # 执行验证
        errors = refresh_service._perform_validation_internal(task, "trace_123")

        # 验证结果
        assert errors == 0  # 没有错误

    def test_service_configuration_loading(self, refresh_service):
        """测试服务配置加载"""
        config = refresh_service._load_config()

        # 验证默认配置
        assert config["incremental_interval_minutes"] == 5
        assert config["full_scan_interval_hours"] == 6
        assert config["validation_interval_hours"] == 24
        assert config["deep_scan_interval_hours"] == 168
        assert config["max_concurrent_tasks"] == 2
        assert config["task_timeout_minutes"] == 30
        assert config["max_task_history"] == 1000

    def test_concurrent_task_limit(self, refresh_service):
        """测试并发任务限制"""
        refresh_service.start()

        # 触发多个任务
        task_ids = []
        for i in range(5):
            task_id = refresh_service.trigger_incremental_refresh()
            task_ids.append(task_id)

        # 验证并发任务数量不超过限制
        running_tasks = [task for task in refresh_service._task_history if task.status == RefreshStatus.RUNNING]
        assert len(running_tasks) <= refresh_service.config["max_concurrent_tasks"]

        refresh_service.stop()

    def test_task_timeout_handling(self, refresh_service):
        """测试任务超时处理"""
        # 创建一个会超时的任务
        task = RefreshTask(task_id="timeout_test", cycle_type=RefreshCycleType.INCREMENTAL)
        task.started_at = datetime.now() - timedelta(minutes=35)  # 超过30分钟

        # 检查是否应该中断
        should_interrupt = refresh_service._should_interrupt_current_task(task)
        assert should_interrupt
