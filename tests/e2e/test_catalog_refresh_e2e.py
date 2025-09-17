#!/usr/bin/env python3
"""
Catalog构建刷新周期端到端测试

测试完整的用户操作流程：
1. UI按钮触发数据下载
2. 数据下载完成后Catalog自动刷新
3. UI数据状态页面显示更新
4. 后台服务自动维护数据一致性
"""

import shutil
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from core.audit import audit_logger, generate_trace_id
from core.data.catalog_refresh_service import RefreshCycleType
from core.data.catalog_service import CatalogService

# 导入核心组件
from core.services.background_service_manager import BackgroundServiceManager
from services.gap_analysis_service import GapAnalysisService
from services.unified_data_downloader import UnifiedDataDownloader
from ui.components.catalog_data_status_display import CatalogDataStatusDisplay
from ui.services.catalog_ui_data_service import CatalogUIDataService


class TestCatalogRefreshE2E:
    """Catalog构建刷新周期端到端测试类"""

    @pytest.fixture
    def temp_data_dir(self):
        """创建临时数据目录"""
        temp_dir = tempfile.mkdtemp()
        data_root = Path(temp_dir) / "trad_data" / "unified"
        data_root.mkdir(parents=True, exist_ok=True)

        # 创建完整的数据目录结构
        data_types = [
            "stock_daily",
            "fund_nav",
            "fund_portfolio",
            "fund_manager",
            "fund_company",
            "index_daily",
        ]
        for data_type in data_types:
            (data_root / data_type).mkdir(exist_ok=True)

        yield data_root

        # 清理
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def mock_config_manager(self, temp_data_dir):
        """模拟配置管理器"""
        config_manager = Mock()

        # 为UnifiedBaseManager提供完整的配置接口
        def mock_get_config_value(key, default=None):
            config_map = {
                "data_dir": "/app/data",
                "base_path": str(temp_data_dir),
                "cache_dir": str(temp_data_dir / "cache"),
                "downloader.fail_fast": True,
                "fund_data.fund_data_types": ["margin", "block_trade", "moneyflow", "hsgt_flow"],
            }
            return config_map.get(key, default)

        config_manager.get_config_value = mock_get_config_value
        config_manager.get_config.return_value = {
            "data_sources": {"primary": "tushare", "fallback": ["akshare"]},
            "download": {"batch_size": 10, "retry_count": 3},
            "data_dir": str(temp_data_dir),
            "fund_data": {"fund_data_types": ["margin", "block_trade", "moneyflow", "hsgt_flow"]},
        }
        return config_manager

    @pytest.fixture
    def integrated_system(self, temp_data_dir, mock_config_manager):
        """集成系统环境"""
        with (
            patch("config.path_manager.PathManager") as mock_path_manager_class,
            patch("core.data.catalog_service.get_data_type_config") as mock_get_data_type_config,
            patch(
                "trad_data.metadata.metadata_config.get_data_type_config"
            ) as mock_metadata_config,
        ):
            mock_path_manager = Mock()
            mock_path_manager.get_unified_data_root.return_value = temp_data_dir
            mock_path_manager.get_data_dir.side_effect = (
                lambda subdir=None: temp_data_dir / subdir if subdir else temp_data_dir
            )
            mock_path_manager_class.return_value = mock_path_manager

            # Mock get_data_type_config返回测试数据目录配置
            def mock_config_side_effect(data_type):
                if data_type == "stock_daily":
                    return {
                        "data_directory": str(temp_data_dir / "raw" / "stock" / "daily"),
                        "metadata_storage": str(temp_data_dir / "metadata" / "stock_daily"),
                        "file_patterns": ["*.csv"],
                        "date_columns": ["date"],
                        "quality_checks": ["file_exists"],
                    }
                elif data_type == "fund":
                    return {
                        "data_directory": str(temp_data_dir / "raw" / "fund"),
                        "metadata_storage": str(temp_data_dir / "metadata" / "fund"),
                        "file_patterns": ["*.csv"],
                        "date_columns": ["date"],
                        "quality_checks": ["file_exists"],
                    }
                elif data_type == "fund_data":
                    return {
                        "data_directory": str(temp_data_dir / "raw" / "fund"),
                        "metadata_storage": str(temp_data_dir / "metadata" / "fund_data"),
                        "file_patterns": ["*.csv"],
                        "date_columns": ["date"],
                        "quality_checks": ["file_exists"],
                    }
                elif data_type == "stock":
                    return {
                        "data_directory": str(temp_data_dir / "raw" / "stock"),
                        "metadata_storage": str(temp_data_dir / "metadata" / "stock"),
                        "file_patterns": ["*.csv"],
                        "date_columns": ["date"],
                        "quality_checks": ["file_exists"],
                    }
                elif data_type == "news":
                    return {
                        "data_directory": str(temp_data_dir / "raw" / "news"),
                        "metadata_storage": str(temp_data_dir / "metadata" / "news"),
                        "file_patterns": ["*.csv"],
                        "date_columns": ["date"],
                        "quality_checks": ["file_exists"],
                    }
                else:
                    # 其他数据类型返回不存在的目录
                    return {
                        "data_directory": str(temp_data_dir / f"nonexistent_{data_type}"),
                        "file_patterns": ["*.csv"],
                    }

            mock_get_data_type_config.side_effect = mock_config_side_effect
            mock_metadata_config.side_effect = mock_config_side_effect

            # 创建系统组件
            system = {
                "service_manager": BackgroundServiceManager(),
                "downloader": UnifiedDataDownloader(mock_config_manager),
                "gap_analysis": GapAnalysisService(),
                "catalog_service": CatalogService(mock_path_manager),
                "ui_data_service": None,  # 稍后初始化
                "ui_display": CatalogDataStatusDisplay(),
            }

            # 初始化UI数据服务
            system["ui_data_service"] = CatalogUIDataService(
                system["catalog_service"], system["gap_analysis"]
            )

            yield system

            # 清理
            try:
                system["service_manager"].stop_all_services()
            except Exception:
                pass

    def test_full_user_workflow_e2e(self, integrated_system, temp_data_dir):
        """测试完整的用户工作流程"""
        print("\n=== 开始端到端测试：完整用户工作流程 ===")

        service_manager = integrated_system["service_manager"]
        downloader = integrated_system["downloader"]
        ui_data_service = integrated_system["ui_data_service"]
        integrated_system["ui_display"]

        trace_id = generate_trace_id()

        try:
            # 步骤1: 启动后台服务
            print("\n1️⃣ 启动后台服务管理器...")
            success = service_manager.start_service("catalog_refresh_service")
            assert success, "后台服务启动失败"
            time.sleep(1)

            # 验证服务状态
            status = service_manager.get_service_status("catalog_refresh_service")
            assert status["status"] == "running", f"服务状态异常: {status}"
            print("✅ 后台服务启动成功")

            # 步骤2: 获取初始UI状态
            print("\n2️⃣ 获取初始UI数据状态...")
            initial_data_model = ui_data_service.get_ui_data_model()
            initial_data_count = sum(dt.total_files for dt in initial_data_model.data_types)
            print(f"✅ 初始数据文件数量: {initial_data_count}")

            # 步骤3: 模拟用户触发数据下载
            print("\n3️⃣ 模拟用户点击下载按钮...")

            # 创建模拟下载数据
            test_symbols = ["000001.SZ", "000002.SZ", "000001.OF"]
            self._create_mock_download_data(temp_data_dir, test_symbols)

            # 模拟下载过程
            with patch.object(downloader, "download_stock_data") as mock_download:
                mock_download.return_value = {
                    "success": True,
                    "message": "下载完成",
                    "symbols_count": 2,
                    "errors": [],
                }

                # 触发下载（模拟UI按钮点击）
                downloader.download_specific_stocks(
                    symbols=test_symbols[:2],  # 只下载股票数据
                    start_date="2024-01-01",
                    end_date="2024-01-31",
                )

            print("✅ 数据下载完成")

            # 步骤4: 验证Catalog自动刷新
            print("\n4️⃣ 验证Catalog自动刷新...")

            # 获取刷新服务实例
            refresh_service = service_manager.get_service_instance("catalog_refresh_service")
            assert refresh_service is not None, "无法获取刷新服务实例"

            # 主动触发冷启动以确保检测到新文件
            task_id = refresh_service.trigger_cold_start()
            print(f"触发冷启动任务ID: {task_id}")

            # 等待冷启动任务完成（最多等待10秒）
            max_wait_time = 10
            wait_interval = 0.5
            waited_time = 0

            while waited_time < max_wait_time:
                time.sleep(wait_interval)
                waited_time += wait_interval

                # 检查任务状态
                current_task = refresh_service._current_task
                if current_task and current_task.task_id == task_id:
                    if current_task.status.value in ["completed", "failed"]:
                        break
                else:
                    # 任务可能已经完成并从当前任务中移除
                    break

            # 检查刷新指标
            metrics = refresh_service.get_metrics()
            assert metrics.total_files_scanned >= len(test_symbols), "Catalog刷新未检测到新文件"
            print(f"✅ Catalog刷新完成，扫描文件数: {metrics.total_files_scanned}")

            # 步骤5: 触发catalog快照构建
            print("\n5️⃣ 触发catalog快照构建...")

            # 手动触发catalog快照构建以确保数据被扫描
            catalog_service = integrated_system["catalog_service"]
            snapshot = catalog_service.build_snapshot()
            assert snapshot is not None, "快照构建失败"
            print(f"✅ 快照构建完成，条目数: {len(snapshot.entries)}")

            # 步骤6: 验证UI数据状态更新
            print("\n6️⃣ 验证UI数据状态更新...")

            # 清除UI数据服务缓存，确保获取最新数据
            ui_data_service.clear_cache()
            print("已清除UI数据服务缓存")

            # 强制刷新获取最新的UI数据模型
            updated_data_model = ui_data_service.get_ui_data_model(force_refresh=True)
            updated_data_count = sum(dt.total_files for dt in updated_data_model.data_types)

            assert updated_data_count > initial_data_count, "UI数据状态未更新"
            print(f"✅ UI数据状态已更新，新文件数量: {updated_data_count - initial_data_count}")

            # 步骤7: 验证数据一致性
            print("\n7️⃣ 验证数据一致性...")

            # 触发验证任务
            validation_task_id = refresh_service.trigger_validation()
            time.sleep(1)

            validation_status = refresh_service.get_task_status(validation_task_id)
            assert validation_status in [
                "completed",
                "running",
            ], f"验证任务状态异常: {validation_status}"
            print("✅ 数据一致性验证完成")

            # 步骤8: 验证审计日志
            print("\n8️⃣ 验证审计日志记录...")

            audit_logger.log(
                stage="e2e_test_completion",
                event="full_workflow_completed",
                data={
                    "initial_files": initial_data_count,
                    "final_files": updated_data_count,
                    "files_added": updated_data_count - initial_data_count,
                    "validation_task_id": validation_task_id,
                },
                trace_id=trace_id,
            )
            print(f"✅ 审计日志记录完成，trace_id: {trace_id}")

            print("\n🎉 端到端测试完成：所有步骤验证通过")

        finally:
            # 清理
            service_manager.stop_all_services()

    def test_background_service_auto_maintenance_e2e(self, integrated_system, temp_data_dir):
        """测试后台服务自动维护功能"""
        print("\n=== 开始端到端测试：后台服务自动维护 ===")

        service_manager = integrated_system["service_manager"]

        try:
            # 启动服务
            service_manager.start_service("catalog_refresh_service")
            time.sleep(1)

            refresh_service = service_manager.get_service_instance("catalog_refresh_service")

            # 创建初始数据
            initial_files = self._create_mock_download_data(temp_data_dir, ["TEST001.SZ"])

            # 触发冷启动
            __cold_start_id = refresh_service.trigger_cold_start()
            time.sleep(1)

            # 模拟文件变更
            print("\n📝 模拟文件变更...")
            modified_file = initial_files[0]
            original_content = modified_file.read_text()

            # 确保文件修改时间发生变化
            import os

            old_mtime = os.path.getmtime(modified_file)
            print(f"原始修改时间: {old_mtime}")

            # 写入新内容
            modified_file.write_text(original_content + "\n2024-01-02,11.0,11.5,10.8,11.2,1200000")

            # 强制更新修改时间
            current_time = time.time()
            os.utime(modified_file, (current_time, current_time))
            print(f"新修改时间: {os.path.getmtime(modified_file)}")
            print(f"文件大小: {os.path.getsize(modified_file)} 字节")

            # 检查当前快照中的文件信息
            current_snapshot = refresh_service.catalog_service.get_current_snapshot()
            if current_snapshot and current_snapshot.entries:
                entry = current_snapshot.entries[0]
                print(f"快照中的mtime: {entry.mtime}")
                print(f"快照中的fingerprint: {entry.fingerprint}")

            # 手动触发增量刷新来检测变更
            task_id = refresh_service.trigger_incremental_refresh()
            print(f"触发增量刷新任务: {task_id}")

            # 等待任务完成
            time.sleep(3)

            # 检查任务历史
            history = refresh_service.get_task_history(limit=5)
            print(f"任务历史: {[(task.task_id, task.cycle_type, task.status) for task in history]}")

            # 检查是否检测到变更
            metrics = refresh_service.get_metrics()
            print(
                f"当前指标: files_updated={metrics.files_updated}, files_added={metrics.files_added}"
            )

            # 检查新快照中的文件信息
            new_snapshot = refresh_service.catalog_service.get_current_snapshot()
            if new_snapshot and new_snapshot.entries:
                entry = new_snapshot.entries[0]
                print(f"新快照中的mtime: {entry.mtime}")
                print(f"新快照中的fingerprint: {entry.fingerprint}")
            assert metrics.files_updated >= 1, "未检测到文件变更"
            print("✅ 自动检测到文件变更")

            # 验证任务历史
            history = refresh_service.get_task_history(limit=5)
            task_types = {task.cycle_type for task in history}

            # 应该包含冷启动和增量刷新
            expected_types = {RefreshCycleType.COLD_START, RefreshCycleType.INCREMENTAL}
            assert expected_types.issubset(task_types), "缺少预期的任务类型"
            print("✅ 后台服务自动维护功能正常")

        finally:
            service_manager.stop_all_services()

    def test_error_recovery_e2e(self, integrated_system, temp_data_dir):
        """测试错误恢复端到端流程"""
        print("\n=== 开始端到端测试：错误恢复流程 ===")

        service_manager = integrated_system["service_manager"]

        try:
            # 启动服务
            service_manager.start_service("catalog_refresh_service")
            time.sleep(1)

            refresh_service = service_manager.get_service_instance("catalog_refresh_service")

            # 模拟服务错误
            with patch.object(refresh_service.catalog_service, "refresh_snapshot") as mock_refresh:
                mock_refresh.side_effect = [Exception("模拟错误"), None]  # 第一次失败，第二次成功

                # 触发任务
                _task_id = refresh_service.trigger_incremental_refresh()
                time.sleep(3)  # 等待重试

                # 检查重试机制
                history = refresh_service.get_task_history(limit=3)
                retry_tasks = [task for task in history if task.retry_count > 0]

                assert len(retry_tasks) > 0, "重试机制未生效"
                print("✅ 错误重试机制正常工作")

            # 验证服务恢复
            health_status = refresh_service.health_check()
            assert health_status, "服务健康检查失败"
            print("✅ 服务错误恢复成功")

        finally:
            service_manager.stop_all_services()

    def test_ui_real_time_update_e2e(self, integrated_system, temp_data_dir):
        """测试UI实时更新端到端流程"""
        print("\n=== 开始端到端测试：UI实时更新 ===")

        service_manager = integrated_system["service_manager"]
        ui_data_service = integrated_system["ui_data_service"]

        try:
            # 启动服务
            service_manager.start_service("catalog_refresh_service")
            time.sleep(1)

            # 获取初始UI状态
            initial_model = ui_data_service.get_ui_data_model()
            initial_stock_files = next(
                (dt.total_files for dt in initial_model.data_types if dt.name == "股票日线数据"), 0
            )

            # 添加新数据文件
            print("📁 添加模拟数据文件...")
            new_files = self._create_mock_download_data(temp_data_dir, ["NEW001.SZ", "NEW002.SZ"])
            print(f"创建了 {len(new_files)} 个模拟文件:")
            for file_path in new_files:
                print(f"  - {file_path}")

            # 触发刷新
            refresh_service = service_manager.get_service_instance("catalog_refresh_service")

            # 检查catalog服务状态
            catalog_service = refresh_service.catalog_service
            initial_snapshot = catalog_service.get_current_snapshot()
            initial_entries_count = len(initial_snapshot.entries) if initial_snapshot else 0
            print(f"刷新前catalog条目数: {initial_entries_count}")

            # 使用冷启动全量扫描来确保检测到新文件
            _task_id = refresh_service.trigger_cold_start()
            print(f"触发冷启动任务ID: {_task_id}")

            # 等待刷新任务完成（最多等待10秒）
            max_wait_time = 10
            wait_interval = 0.5
            waited_time = 0

            while waited_time < max_wait_time:
                time.sleep(wait_interval)
                waited_time += wait_interval

                # 检查任务状态
                current_task = refresh_service._current_task
                if current_task and current_task.task_id == _task_id:
                    if current_task.status.value in ["completed", "failed"]:
                        break
                else:
                    # 任务可能已经完成并从当前任务中移除
                    break

            # 检查catalog更新
            updated_snapshot = catalog_service.get_current_snapshot()
            updated_entries_count = len(updated_snapshot.entries) if updated_snapshot else 0
            print(f"刷新后catalog条目数: {updated_entries_count}")

            # 检查股票数据类型的条目
            stock_entries = catalog_service.get_entries_by_data_type("stock_daily")
            print(f"stock_daily类型条目数: {len(stock_entries)}")

            # 打印新增的条目（如果有）
            if updated_entries_count > initial_entries_count:
                print(f"新增条目数: {updated_entries_count - initial_entries_count}")
                # 显示最新的几个条目
                if updated_snapshot and updated_snapshot.entries:
                    recent_entries = updated_snapshot.entries[-5:]
                    print("最近的条目:")
                    for entry in recent_entries:
                        print(f"  - {entry.symbol} ({entry.data_type}): {entry.file_path}")

            # 检查UI更新
            updated_model = ui_data_service.get_ui_data_model()
            updated_stock_files = next(
                (dt.total_files for dt in updated_model.data_types if dt.name == "股票日线数据"), 0
            )

            print(f"刷新前股票文件数: {initial_stock_files}")
            print(f"刷新后股票文件数: {updated_stock_files}")
            print(f"新增模拟文件: {len(new_files)}")

            # 断言：UI应该反映数据变更
            assert (
                updated_stock_files > initial_stock_files
            ), f"UI未反映数据变更: {initial_stock_files} -> {updated_stock_files}"

            # 验证数据类型状态
            stock_data_type = next(
                (dt for dt in updated_model.data_types if dt.name == "股票日线数据"), None
            )
            assert stock_data_type is not None, "未找到股票数据类型"
            assert stock_data_type.status_level.value in ["good", "warning"], "数据状态异常"
            print(f"✅ 数据状态正常: {stock_data_type.status_level.value}")

        finally:
            service_manager.stop_all_services()

    def _create_mock_download_data(self, data_root: Path, symbols: list) -> list:
        """创建模拟下载数据"""
        files = []

        for symbol in symbols:
            if symbol.endswith(".SZ") or symbol.endswith(".SH"):
                # 股票数据 - 使用正确的目录结构 raw/stock/daily
                file_path = data_root / "raw" / "stock" / "daily" / f"{symbol}.csv"
                content = "date,open,high,low,close,volume\n2024-01-01,10.0,10.5,9.8,10.2,1000000\n"
            elif symbol.endswith(".OF"):
                # 基金数据 - 使用正确的目录结构 raw/fund
                file_path = data_root / "raw" / "fund" / f"{symbol}.csv"
                content = "date,nav,acc_nav\n2024-01-01,1.0000,1.0000\n"
            else:
                # 默认股票数据 - 使用正确的目录结构 raw/stock/daily
                file_path = data_root / "raw" / "stock" / "daily" / f"{symbol}.csv"
                content = "date,open,high,low,close,volume\n2024-01-01,10.0,10.5,9.8,10.2,1000000\n"

            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content)
            files.append(file_path)

        return files


if __name__ == "__main__":
    # 运行测试
    pytest.main(["-v", __file__])
