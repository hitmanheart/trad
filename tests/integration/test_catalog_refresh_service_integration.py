"""CatalogRefreshService集成测试

测试数据目录刷新服务与其他组件的集成：
- 与后台服务管理器的集成
- 与CatalogService的协作
- 与PathManager的协作
- 完整的刷新周期测试
- 实际文件系统操作测试
"""

import shutil
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from config.path_manager import PathManager
from core.data.catalog_refresh_service import CatalogRefreshService, RefreshCycleType
from core.services.background_service_manager import BackgroundServiceManager


class TestCatalogRefreshServiceIntegration:
    """CatalogRefreshService集成测试类"""

    @pytest.fixture
    def temp_data_dir(self):
        """创建临时数据目录"""
        temp_dir = tempfile.mkdtemp()
        data_root = Path(temp_dir) / "trad_data" / "unified"
        data_root.mkdir(parents=True, exist_ok=True)

        # 创建测试数据目录结构
        (data_root / "stock_daily").mkdir(exist_ok=True)
        (data_root / "fund_nav").mkdir(exist_ok=True)
        (data_root / "fund_portfolio").mkdir(exist_ok=True)
        (data_root / "fund_manager").mkdir(exist_ok=True)
        (data_root / "fund_company").mkdir(exist_ok=True)
        (data_root / "index_daily").mkdir(exist_ok=True)

        yield data_root

        # 清理
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def sample_data_files(self, temp_data_dir):
        """创建示例数据文件"""
        files = []

        # 股票日线数据
        stock_file = temp_data_dir / "stock_daily" / "000001.SZ.csv"
        stock_file.write_text(
            "date,open,high,low,close,volume\n2024-01-01,10.0,10.5,9.8,10.2,1000000\n"
        )
        files.append(stock_file)

        # 基金净值数据
        fund_file = temp_data_dir / "fund_nav" / "000001.OF.csv"
        fund_file.write_text("date,nav,acc_nav\n2024-01-01,1.0000,1.0000\n")
        files.append(fund_file)

        # 指数日线数据
        index_file = temp_data_dir / "index_daily" / "000001.SH.csv"
        index_file.write_text(
            "date,open,high,low,close,volume\n2024-01-01,3000.0,3050.0,2980.0,3020.0,5000000\n"
        )
        files.append(index_file)

        return files

    @pytest.fixture
    def service_manager(self, temp_data_dir):
        """创建后台服务管理器实例"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            manager = BackgroundServiceManager()
            yield manager

            # 清理
            try:
                manager.stop_all_services()
            except Exception:
                pass

    def test_service_registration_in_manager(self, service_manager):
        """测试服务在管理器中的注册"""
        # 检查CatalogRefreshService是否已注册
        services = service_manager.get_all_services_status()
        catalog_service_found = any(
            service["service_id"] == "catalog_refresh_service" for service in services
        )
        assert catalog_service_found, "CatalogRefreshService未在后台服务管理器中注册"

    def test_service_start_stop_via_manager(self, service_manager):
        """测试通过管理器启动和停止服务"""
        # 启动服务
        success = service_manager.start_service("catalog_refresh_service")
        assert success, "启动CatalogRefreshService失败"

        # 检查服务状态
        time.sleep(1)  # 等待服务启动
        status = service_manager.get_service_status("catalog_refresh_service")
        assert status["status"] == "running", f"服务状态不正确: {status}"

        # 停止服务
        success = service_manager.stop_service("catalog_refresh_service")
        assert success, "停止CatalogRefreshService失败"

        # 检查服务状态
        time.sleep(1)  # 等待服务停止
        status = service_manager.get_service_status("catalog_refresh_service")
        assert status["status"] == "stopped", f"服务状态不正确: {status}"

    def test_service_health_check_via_manager(self, service_manager):
        """测试通过管理器进行健康检查"""
        # 启动服务
        service_manager.start_service("catalog_refresh_service")
        time.sleep(1)

        # 获取服务实例
        service_instance = service_manager.get_service_instance("catalog_refresh_service")
        assert service_instance is not None, "无法获取服务实例"
        assert isinstance(service_instance, CatalogRefreshService), "服务实例类型不正确"

        # 健康检查
        health_status = service_instance.health_check()
        assert health_status, "健康检查失败"

        # 停止服务
        service_manager.stop_service("catalog_refresh_service")

    def test_catalog_service_integration(self, temp_data_dir, sample_data_files):
        """测试与CatalogService的集成"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            # 创建CatalogRefreshService
            refresh_service = CatalogRefreshService()
            refresh_service.start()

            try:
                # 触发冷启动
                task_id = refresh_service.trigger_cold_start()
                assert task_id is not None

                # 等待任务完成
                time.sleep(2)

                # 检查任务状态
                status = refresh_service.get_task_status(task_id)
                assert status in ["completed", "running"], f"任务状态异常: {status}"

                # 检查指标
                metrics = refresh_service.get_metrics()
                assert metrics.total_files_scanned >= len(sample_data_files), "扫描文件数量不正确"

            finally:
                refresh_service.stop()

    def test_full_refresh_cycle(self, temp_data_dir, sample_data_files):
        """测试完整的刷新周期"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            refresh_service = CatalogRefreshService()
            refresh_service.start()

            try:
                # 1. 冷启动
                cold_start_id = refresh_service.trigger_cold_start()
                time.sleep(1)

                # 2. 增量刷新
                incremental_id = refresh_service.trigger_incremental_refresh()
                time.sleep(1)

                # 3. 验证
                validation_id = refresh_service.trigger_validation()
                time.sleep(1)

                # 4. 全量扫描
                full_scan_id = refresh_service.trigger_full_scan()
                time.sleep(1)

                # 检查任务历史
                history = refresh_service.get_task_history(limit=10)
                assert len(history) >= 4, "任务历史记录不完整"

                # 验证不同类型的任务都存在
                task_types = {task.cycle_type for task in history}
                expected_types = {
                    RefreshCycleType.COLD_START,
                    RefreshCycleType.INCREMENTAL,
                    RefreshCycleType.VALIDATION,
                    RefreshCycleType.FULL_SCAN,
                }
                assert expected_types.issubset(task_types), "任务类型不完整"

            finally:
                refresh_service.stop()

    def test_file_change_detection(self, temp_data_dir, sample_data_files):
        """测试文件变更检测"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            refresh_service = CatalogRefreshService()
            refresh_service.start()

            try:
                # 初始扫描
                refresh_service.trigger_cold_start()
                time.sleep(1)

                initial_metrics = refresh_service.get_metrics()
                initial_scanned = initial_metrics.total_files_scanned

                # 添加新文件
                new_file = temp_data_dir / "stock_daily" / "000002.SZ.csv"
                new_file.write_text(
                    "date,open,high,low,close,volume\n2024-01-02,11.0,11.5,10.8,11.2,1200000\n"
                )

                # 修改现有文件
                existing_file = sample_data_files[0]
                existing_file.write_text(
                    "date,open,high,low,close,volume\n2024-01-01,10.0,10.5,9.8,10.2,1000000\n2024-01-02,10.2,10.7,10.0,10.4,1100000\n"
                )

                # 执行增量刷新
                refresh_service.trigger_incremental_refresh()
                time.sleep(2)

                # 检查变更检测
                updated_metrics = refresh_service.get_metrics()
                assert updated_metrics.files_added >= 1, "未检测到新增文件"
                assert updated_metrics.files_updated >= 1, "未检测到文件更新"

            finally:
                refresh_service.stop()

    def test_error_handling_and_retry(self, temp_data_dir):
        """测试错误处理和重试机制"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            refresh_service = CatalogRefreshService()

            # 模拟CatalogService错误
            with patch.object(refresh_service.catalog_service, "refresh_snapshot") as mock_refresh:
                mock_refresh.side_effect = Exception("模拟错误")

                refresh_service.start()

                try:
                    # 触发任务
                    task_id = refresh_service.trigger_incremental_refresh()
                    time.sleep(2)

                    # 检查任务状态
                    status = refresh_service.get_task_status(task_id)
                    assert status in ["failed", "running"], f"任务状态异常: {status}"

                    # 检查任务历史中的重试记录
                    history = refresh_service.get_task_history(limit=5)
                    failed_tasks = [task for task in history if task.status.value == "failed"]
                    if failed_tasks:
                        assert failed_tasks[0].retry_count > 0, "未进行重试"

                finally:
                    refresh_service.stop()

    def test_concurrent_task_execution(self, temp_data_dir, sample_data_files):
        """测试并发任务执行"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            refresh_service = CatalogRefreshService()
            refresh_service.start()

            try:
                # 同时触发多个任务
                task_ids = []
                for i in range(5):
                    if i % 2 == 0:
                        task_id = refresh_service.trigger_incremental_refresh()
                    else:
                        task_id = refresh_service.trigger_validation()
                    task_ids.append(task_id)

                # 等待任务执行
                time.sleep(3)

                # 检查任务状态
                completed_count = 0
                for task_id in task_ids:
                    status = refresh_service.get_task_status(task_id)
                    if status == "completed":
                        completed_count += 1

                assert completed_count > 0, "没有任务完成"

                # 检查并发限制
                history = refresh_service.get_task_history(limit=10)
                max_concurrent = refresh_service.config["max_concurrent_tasks"]

                # 验证同时运行的任务数量不超过限制
                running_tasks = [task for task in history if task.status.value == "running"]
                assert len(running_tasks) <= max_concurrent, (
                    f"并发任务数量超过限制: {len(running_tasks)} > {max_concurrent}"
                )

            finally:
                refresh_service.stop()

    def test_service_restart_recovery(self, service_manager):
        """测试服务重启和恢复"""
        # 启动服务
        service_manager.start_service("catalog_refresh_service")
        time.sleep(1)

        # 获取初始状态
        initial_status = service_manager.get_service_status("catalog_refresh_service")
        assert initial_status["status"] == "running"

        # 重启服务
        success = service_manager.restart_service("catalog_refresh_service")
        assert success, "重启服务失败"

        time.sleep(2)  # 等待重启完成

        # 检查重启后状态
        restarted_status = service_manager.get_service_status("catalog_refresh_service")
        assert restarted_status["status"] == "running", "重启后服务状态不正确"

        # 验证服务功能正常
        service_instance = service_manager.get_service_instance("catalog_refresh_service")
        assert service_instance.health_check(), "重启后健康检查失败"

        # 停止服务
        service_manager.stop_service("catalog_refresh_service")

    def test_metrics_collection(self, temp_data_dir, sample_data_files):
        """测试指标收集"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock(spec=PathManager)
            mock_path_manager.get_data_dir.return_value = temp_data_dir
            mock_path_manager_class.return_value = mock_path_manager

            refresh_service = CatalogRefreshService()
            refresh_service.start()

            try:
                # 执行各种操作
                refresh_service.trigger_cold_start()
                time.sleep(1)

                refresh_service.trigger_incremental_refresh()
                time.sleep(1)

                refresh_service.trigger_validation()
                time.sleep(1)

                # 检查指标
                metrics = refresh_service.get_metrics()

                # 验证指标数据
                assert metrics.total_files_scanned >= 0, "扫描文件数量指标异常"
                assert metrics.files_added >= 0, "新增文件数量指标异常"
                assert metrics.files_updated >= 0, "更新文件数量指标异常"
                assert metrics.files_removed >= 0, "删除文件数量指标异常"
                assert metrics.validation_errors >= 0, "验证错误数量指标异常"
                assert metrics.reconciliation_fixes >= 0, "修复数量指标异常"

                # 检查时间指标
                assert (
                    metrics.last_full_scan_duration is None or metrics.last_full_scan_duration >= 0
                )
                assert (
                    metrics.last_incremental_duration is None
                    or metrics.last_incremental_duration >= 0
                )

            finally:
                refresh_service.stop()
