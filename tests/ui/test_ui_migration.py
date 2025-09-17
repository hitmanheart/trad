#!/usr/bin/env python3
"""
UI层数据访问迁移测试套件

全面测试UI层数据访问接口迁移的正确性、性能和稳定性。
确保迁移过程不会破坏现有功能，新接口能够正确替代旧接口。

测试范围：
1. 统一UI数据服务功能测试
2. 迁移适配器功能测试
3. 迁移管理器功能测试
4. 新旧接口兼容性测试
5. 性能对比测试
6. 错误处理和降级测试

Author: AI Assistant
Date: 2024-12-19
"""

import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from trad_data.data_type_definitions import DataType
from ui.adapters.data_access_migration_adapter import (
    DataAccessMigrationAdapter,
    MigrationConfig,
    MigrationStrategy,
    PerformanceMetrics,
)
from ui.migration.ui_migration_manager import (
    ComponentMigrationPlan,
    ComponentMigrationStatus,
    ComponentStatus,
    MigrationPhase,
    UIMigrationManager,
)

# 导入被测试的模块
from ui.services.unified_ui_data_service import (
    UIDataOperation,
    UIDataSummary,
    UISymbolStatus,
    UnifiedUIDataService,
)


class TestUnifiedUIDataService(unittest.TestCase):
    """统一UI数据服务测试"""

    def setUp(self):
        """测试前准备"""
        self.config = {"ui_cache_ttl": 300, "max_symbols_per_request": 1000}

        # Mock底层服务
        with patch("ui.services.unified_ui_data_service.UnifiedDataAccessService"):
            self.service = UnifiedUIDataService(self.config)

    def test_initialization(self):
        """测试初始化"""
        self.assertIsNotNone(self.service)
        self.assertEqual(self.service.cache_ttl, 300)
        self.assertEqual(self.service.max_symbols_per_request, 1000)

    @patch("ui.services.unified_ui_data_service.unified_data_type_manager")
    def test_get_data_overview(self, mock_type_manager):
        """测试获取数据概览"""
        # Mock数据类型管理器
        mock_type_manager.get_primary_types.return_value = [DataType.STOCK_DAILY]
        mock_type_manager.get_storage_key.return_value = "stock_daily"
        mock_type_manager.get_display_name.return_value = "股票日线数据"

        # Mock统一数据访问服务
        mock_coverage = Mock()
        mock_coverage.expected_symbols = 1000
        mock_coverage.total_symbols = 800
        mock_coverage.coverage_percentage = 0.8
        mock_coverage.total_files = 800
        mock_coverage.total_size = 1024 * 1024 * 100  # 100MB
        mock_coverage.date_range_start = datetime(2023, 1, 1)
        mock_coverage.date_range_end = datetime(2024, 1, 1)
        mock_coverage.last_updated = datetime.now()

        self.service.unified_service.get_data_coverage.return_value = mock_coverage

        # 执行测试
        summaries = self.service.get_data_overview()

        # 验证结果
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        self.assertIsInstance(summary, UIDataSummary)
        self.assertEqual(summary.data_type, DataType.STOCK_DAILY.value)
        self.assertEqual(summary.display_name, "股票日线数据")
        self.assertEqual(summary.total_symbols, 1000)
        self.assertEqual(summary.covered_symbols, 800)
        self.assertEqual(summary.coverage_percentage, 0.8)
        self.assertEqual(summary.status, "healthy")

    @patch("ui.services.unified_ui_data_service.unified_data_type_manager")
    def test_get_symbol_status_list(self, mock_type_manager):
        """测试获取标的状态列表"""
        # Mock数据类型管理器
        mock_type_manager.get_storage_key.return_value = "stock_daily"

        # Mock统一数据访问服务
        self.service.unified_service.get_available_symbols.return_value = {"000001", "000002"}

        mock_symbol_status = Mock()
        mock_symbol_status.symbol = "000001"
        mock_symbol_status.has_data = True
        mock_symbol_status.file_count = 10
        mock_symbol_status.total_size = 1024 * 1024  # 1MB
        mock_symbol_status.date_range_start = datetime(2023, 1, 1)
        mock_symbol_status.date_range_end = datetime(2024, 1, 1)
        mock_symbol_status.quality_score = 0.95
        mock_symbol_status.gaps_count = 0
        mock_symbol_status.last_updated = datetime.now()

        self.service.unified_service.get_symbol_data_status.return_value = mock_symbol_status

        # 执行测试
        status_list = self.service.get_symbol_status_list(DataType.STOCK_DAILY, ["000001"])

        # 验证结果
        self.assertEqual(len(status_list), 1)
        status = status_list[0]
        self.assertIsInstance(status, UISymbolStatus)
        self.assertEqual(status.symbol, "000001")
        self.assertEqual(status.data_type, DataType.STOCK_DAILY.value)
        self.assertTrue(status.has_data)
        self.assertEqual(status.status, "complete")

    def test_trigger_data_download_dry_run(self):
        """测试触发数据下载（试运行）"""
        # 执行试运行
        operation = self.service.trigger_data_download(
            DataType.STOCK_DAILY,
            ["000001", "000002"],
            datetime(2023, 1, 1),
            datetime(2024, 1, 1),
            dry_run=True,
        )

        # 验证结果
        self.assertIsInstance(operation, UIDataOperation)
        self.assertEqual(operation.operation_type, "download")
        self.assertEqual(operation.data_type, DataType.STOCK_DAILY.value)
        self.assertEqual(operation.symbols, ["000001", "000002"])
        self.assertEqual(operation.status, "completed")
        self.assertEqual(operation.progress, 1.0)
        self.assertTrue(operation.results["dry_run"])

    def test_trigger_data_download_validation(self):
        """测试数据下载参数验证"""
        # 测试标的数量超限
        large_symbols = [f"{i:06d}" for i in range(2000)]  # 超过max_symbols_per_request

        operation = self.service.trigger_data_download(DataType.STOCK_DAILY, large_symbols)

        # 验证结果
        self.assertEqual(operation.status, "failed")
        self.assertIn("标的数量超过限制", operation.message)

    def test_refresh_data_index(self):
        """测试刷新数据索引"""
        # Mock统一数据访问服务
        self.service.unified_service.refresh_data_index = Mock()

        # 执行测试
        operation = self.service.refresh_data_index(DataType.STOCK_DAILY)

        # 验证结果
        self.assertIsInstance(operation, UIDataOperation)
        self.assertEqual(operation.operation_type, "refresh")
        self.assertEqual(operation.data_type, DataType.STOCK_DAILY.value)
        self.assertEqual(operation.status, "completed")
        self.assertEqual(operation.progress, 1.0)

        # 验证调用
        self.service.unified_service.refresh_data_index.assert_called_once()

    def test_get_legacy_data_status(self):
        """测试获取传统格式数据状态"""
        # Mock数据类型管理器
        with patch("ui.services.unified_ui_data_service.unified_data_type_manager") as mock_manager:
            mock_manager.from_catalog_string.return_value = DataType.STOCK_DAILY

            # Mock _build_data_summary方法
            mock_summary = UIDataSummary(
                data_type=DataType.STOCK_DAILY.value,
                display_name="股票日线数据",
                total_symbols=1000,
                covered_symbols=800,
                coverage_percentage=0.8,
                total_files=800,
                total_size_mb=100.0,
                date_range_start=datetime(2023, 1, 1),
                date_range_end=datetime(2024, 1, 1),
                last_updated=datetime.now(),
                status="healthy",
                issues=[],
            )

            with patch.object(self.service, "_build_data_summary", return_value=mock_summary):
                # 执行测试
                result = self.service.get_legacy_data_status("stock_daily")

                # 验证结果
                self.assertEqual(result["data_type"], "stock_daily")
                self.assertEqual(result["total_symbols"], 1000)
                self.assertEqual(result["covered_symbols"], 800)
                self.assertEqual(result["coverage_rate"], 0.8)
                self.assertEqual(result["status"], "healthy")


class TestDataAccessMigrationAdapter(unittest.TestCase):
    """数据访问迁移适配器测试"""

    def setUp(self):
        """测试前准备"""
        self.config = MigrationConfig(
            strategy=MigrationStrategy.NEW_WITH_FALLBACK,
            rollout_percentage=0.5,
            enable_performance_tracking=True,
        )

        with patch("ui.adapters.data_access_migration_adapter.get_unified_ui_data_service"):
            self.adapter = DataAccessMigrationAdapter(self.config)

    def test_initialization(self):
        """测试初始化"""
        self.assertIsNotNone(self.adapter)
        self.assertEqual(self.adapter.config.strategy, MigrationStrategy.NEW_WITH_FALLBACK)
        self.assertEqual(self.adapter.config.rollout_percentage, 0.5)
        self.assertTrue(self.adapter.config.enable_performance_tracking)

    def test_migration_wrapper_old_only(self):
        """测试迁移装饰器 - 仅旧接口"""
        # 设置策略为仅使用旧接口
        self.adapter.config.strategy = MigrationStrategy.OLD_ONLY

        # 创建测试函数
        @self.adapter.migration_wrapper("test_component")
        def test_function():
            return "old_result"

        # 执行测试
        result = test_function()

        # 验证结果
        self.assertEqual(result, "old_result")

    def test_migration_wrapper_new_with_fallback(self):
        """测试迁移装饰器 - 新接口带降级"""
        # 设置策略
        self.adapter.config.strategy = MigrationStrategy.NEW_WITH_FALLBACK

        # Mock新接口转换失败，应该降级到旧接口
        with patch.object(
            self.adapter, "_convert_to_new_interface_call", side_effect=Exception("新接口失败")
        ):

            @self.adapter.migration_wrapper("test_component")
            def test_function():
                return "old_result"

            # 执行测试
            result = test_function()

            # 验证结果（应该降级到旧接口）
            self.assertEqual(result, "old_result")

    def test_convert_to_new_interface_call(self):
        """测试新接口调用转换"""
        # Mock统一UI数据服务
        mock_service = Mock()
        mock_service.get_data_overview.return_value = ["summary1", "summary2"]
        self.adapter.unified_service = mock_service

        # 测试get_data_overview转换
        result = self.adapter._convert_to_new_interface_call("get_data_overview")

        # 验证结果
        self.assertEqual(result, ["summary1", "summary2"])
        mock_service.get_data_overview.assert_called_once()

    def test_convert_to_new_interface_call_with_params(self):
        """测试带参数的新接口调用转换"""
        # Mock统一UI数据服务
        mock_service = Mock()
        mock_service.get_symbol_status_list.return_value = ["status1"]
        self.adapter.unified_service = mock_service

        # Mock数据类型管理器
        with patch(
            "ui.adapters.data_access_migration_adapter.unified_data_type_manager"
        ) as mock_manager:
            mock_manager.from_catalog_string.return_value = DataType.STOCK_DAILY

            # 测试get_symbol_status_list转换
            result = self.adapter._convert_to_new_interface_call(
                "get_symbol_status_list", "stock_daily", ["000001"], limit=50
            )

            # 验证结果
            self.assertEqual(result, ["status1"])
            mock_service.get_symbol_status_list.assert_called_once_with(
                DataType.STOCK_DAILY, ["000001"], 50
            )

    def test_performance_metrics_recording(self):
        """测试性能指标记录"""
        # 记录性能指标
        self.adapter._record_performance_metric("new", "test_method", 0.5, True, None, "trace123")

        # 验证指标记录
        self.assertEqual(len(self.adapter.performance_metrics), 1)
        metric = self.adapter.performance_metrics[0]
        self.assertEqual(metric.interface_type, "new")
        self.assertEqual(metric.method_name, "test_method")
        self.assertEqual(metric.execution_time, 0.5)
        self.assertTrue(metric.success)
        self.assertEqual(metric.trace_id, "trace123")

    def test_get_migration_status(self):
        """测试获取迁移状态"""
        # 添加一些性能指标
        now = datetime.now()
        self.adapter.performance_metrics = [
            PerformanceMetrics("old", "method1", 0.1, True, None, now, "trace1"),
            PerformanceMetrics("new", "method1", 0.08, True, None, now, "trace2"),
            PerformanceMetrics("old", "method2", 0.2, False, "error", now, "trace3"),
        ]

        # 获取状态
        status = self.adapter.get_migration_status()

        # 验证结果
        self.assertEqual(status["strategy"], MigrationStrategy.NEW_WITH_FALLBACK.value)
        self.assertEqual(status["rollout_percentage"], 0.5)
        self.assertIn("recent_calls", status)
        self.assertEqual(status["recent_calls"]["old_interface"], 2)
        self.assertEqual(status["recent_calls"]["new_interface"], 1)

    def test_update_migration_config(self):
        """测试更新迁移配置"""
        # 创建新配置
        new_config = MigrationConfig(
            strategy=MigrationStrategy.GRADUAL_ROLLOUT, rollout_percentage=0.8
        )

        # 更新配置
        self.adapter.update_migration_config(new_config)

        # 验证更新
        self.assertEqual(self.adapter.config.strategy, MigrationStrategy.GRADUAL_ROLLOUT)
        self.assertEqual(self.adapter.config.rollout_percentage, 0.8)


class TestUIMigrationManager(unittest.TestCase):
    """UI迁移管理器测试"""

    def setUp(self):
        """测试前准备"""
        # 创建临时配置文件
        self.temp_config = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        self.temp_config.close()

        with patch("ui.migration.ui_migration_manager.get_migration_adapter"):
            self.manager = UIMigrationManager(self.temp_config.name)

    def tearDown(self):
        """测试后清理"""
        # 删除临时文件
        if os.path.exists(self.temp_config.name):
            os.unlink(self.temp_config.name)

    def test_initialization(self):
        """测试初始化"""
        self.assertIsNotNone(self.manager)
        self.assertEqual(self.manager.current_phase, MigrationPhase.PLANNING)
        self.assertEqual(self.manager.config_file, self.temp_config.name)

    def test_create_migration_plan(self):
        """测试创建迁移计划"""
        # 创建迁移计划
        plans = self.manager.create_migration_plan()

        # 验证计划
        self.assertGreater(len(plans), 0)
        self.assertEqual(self.manager.current_phase, MigrationPhase.PREPARATION)

        # 验证计划内容
        for plan_name, plan in plans.items():
            self.assertIsInstance(plan, ComponentMigrationPlan)
            self.assertEqual(plan.component_name, plan_name)
            self.assertIn(plan.priority, [1, 2, 3, 4, 5])
            self.assertIn(plan.risk_level, ["low", "medium", "high"])
            self.assertIsInstance(plan.migration_strategy, MigrationStrategy)

        # 验证状态初始化
        for plan_name in plans.keys():
            self.assertIn(plan_name, self.manager.migration_status)
            status = self.manager.migration_status[plan_name]
            self.assertEqual(status.status, ComponentStatus.NOT_STARTED)
            self.assertEqual(status.progress_percentage, 0.0)

    def test_analyze_component_dependencies(self):
        """测试分析组件依赖关系"""
        # 测试已知组件的依赖
        deps = self.manager._analyze_component_dependencies("data_management_page")
        self.assertIn("catalog_ui_data_service", deps)

        deps = self.manager._analyze_component_dependencies("catalog_ui_data_service")
        self.assertEqual(deps, [])

    def test_determine_migration_strategy(self):
        """测试确定迁移策略"""
        # 高风险组件
        high_risk_comp = {"risk_level": "high"}
        strategy = self.manager._determine_migration_strategy(high_risk_comp)
        self.assertEqual(strategy, MigrationStrategy.NEW_WITH_FALLBACK)

        # 中风险组件
        medium_risk_comp = {"risk_level": "medium"}
        strategy = self.manager._determine_migration_strategy(medium_risk_comp)
        self.assertEqual(strategy, MigrationStrategy.GRADUAL_ROLLOUT)

        # 低风险组件
        low_risk_comp = {"risk_level": "low"}
        strategy = self.manager._determine_migration_strategy(low_risk_comp)
        self.assertEqual(strategy, MigrationStrategy.NEW_ONLY)

    def test_check_dependencies(self):
        """测试检查组件依赖"""
        # 创建测试计划和状态
        self.manager.migration_plans = {
            "comp_a": ComponentMigrationPlan(
                component_name="comp_a",
                component_path="path/a",
                priority=1,
                dependencies=[],
                estimated_effort=4,
                risk_level="low",
                migration_strategy=MigrationStrategy.NEW_ONLY,
                test_requirements=[],
                rollback_plan="",
                notes="",
            ),
            "comp_b": ComponentMigrationPlan(
                component_name="comp_b",
                component_path="path/b",
                priority=2,
                dependencies=["comp_a"],
                estimated_effort=4,
                risk_level="low",
                migration_strategy=MigrationStrategy.NEW_ONLY,
                test_requirements=[],
                rollback_plan="",
                notes="",
            ),
        }

        self.manager.migration_status = {
            "comp_a": ComponentMigrationStatus(
                component_name="comp_a",
                status=ComponentStatus.COMPLETED,
                progress_percentage=1.0,
                started_at=datetime.now(),
                completed_at=datetime.now(),
                current_strategy=MigrationStrategy.NEW_ONLY,
                performance_metrics={},
                issues=[],
                last_updated=datetime.now(),
            ),
            "comp_b": ComponentMigrationStatus(
                component_name="comp_b",
                status=ComponentStatus.NOT_STARTED,
                progress_percentage=0.0,
                started_at=None,
                completed_at=None,
                current_strategy=MigrationStrategy.NEW_ONLY,
                performance_metrics={},
                issues=[],
                last_updated=datetime.now(),
            ),
        }

        # 测试依赖检查
        self.assertTrue(self.manager._check_dependencies("comp_a"))  # 无依赖
        self.assertTrue(self.manager._check_dependencies("comp_b"))  # 依赖已完成

        # 修改依赖状态为未完成
        self.manager.migration_status["comp_a"].status = ComponentStatus.IN_PROGRESS
        self.assertFalse(self.manager._check_dependencies("comp_b"))  # 依赖未完成

    def test_generate_migration_report(self):
        """测试生成迁移报告"""
        # 创建测试状态
        self.manager.migration_status = {
            "comp1": ComponentMigrationStatus(
                component_name="comp1",
                status=ComponentStatus.COMPLETED,
                progress_percentage=1.0,
                started_at=datetime.now(),
                completed_at=datetime.now(),
                current_strategy=MigrationStrategy.NEW_ONLY,
                performance_metrics={},
                issues=[],
                last_updated=datetime.now(),
            ),
            "comp2": ComponentMigrationStatus(
                component_name="comp2",
                status=ComponentStatus.IN_PROGRESS,
                progress_percentage=0.5,
                started_at=datetime.now(),
                completed_at=None,
                current_strategy=MigrationStrategy.GRADUAL_ROLLOUT,
                performance_metrics={},
                issues=["测试问题"],
                last_updated=datetime.now(),
            ),
            "comp3": ComponentMigrationStatus(
                component_name="comp3",
                status=ComponentStatus.FAILED,
                progress_percentage=0.2,
                started_at=datetime.now(),
                completed_at=None,
                current_strategy=MigrationStrategy.NEW_WITH_FALLBACK,
                performance_metrics={},
                issues=["迁移失败"],
                last_updated=datetime.now(),
            ),
        }

        # Mock性能报告
        with patch.object(
            self.manager.migration_adapter, "get_performance_report", return_value={}
        ):
            # 生成报告
            report = self.manager.generate_migration_report()

            # 验证报告
            self.assertIsNotNone(report.report_id)
            self.assertEqual(report.components_total, 3)
            self.assertEqual(report.components_completed, 1)
            self.assertEqual(report.components_in_progress, 1)
            self.assertEqual(report.components_failed, 1)
            self.assertAlmostEqual(report.overall_progress, (1.0 + 0.5 + 0.2) / 3, places=2)
            self.assertIn("测试问题", report.issues_summary)
            self.assertIn("迁移失败", report.issues_summary)

    def test_config_persistence(self):
        """测试配置持久化"""
        # 创建迁移计划
        plans = self.manager.create_migration_plan()

        # 保存配置
        self.manager._save_migration_config()

        # 验证文件存在
        self.assertTrue(os.path.exists(self.temp_config.name))

        # 读取配置文件
        with open(self.temp_config.name, encoding="utf-8") as f:
            config_data = json.load(f)

        # 验证配置内容
        self.assertEqual(config_data["current_phase"], MigrationPhase.PREPARATION.value)
        self.assertIn("migration_plans", config_data)
        self.assertIn("migration_status", config_data)

        # 创建新管理器实例，测试加载
        with patch("ui.migration.ui_migration_manager.get_migration_adapter"):
            new_manager = UIMigrationManager(self.temp_config.name)

            # 验证加载的配置
            self.assertEqual(new_manager.current_phase, MigrationPhase.PREPARATION)
            self.assertEqual(len(new_manager.migration_plans), len(plans))
            self.assertEqual(len(new_manager.migration_status), len(plans))


class TestMigrationIntegration(unittest.TestCase):
    """迁移集成测试"""

    def setUp(self):
        """测试前准备"""
        # 创建临时配置文件
        self.temp_config = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        self.temp_config.close()

    def tearDown(self):
        """测试后清理"""
        if os.path.exists(self.temp_config.name):
            os.unlink(self.temp_config.name)

    @patch("ui.services.unified_ui_data_service.UnifiedDataAccessService")
    @patch("ui.adapters.data_access_migration_adapter.get_unified_ui_data_service")
    def test_end_to_end_migration_flow(self, mock_get_service, mock_unified_service):
        """测试端到端迁移流程"""
        # Mock服务
        mock_service = Mock()
        mock_get_service.return_value = mock_service

        # 创建迁移管理器
        manager = UIMigrationManager(self.temp_config.name)

        # 1. 创建迁移计划
        plans = manager.create_migration_plan()
        self.assertGreater(len(plans), 0)
        self.assertEqual(manager.current_phase, MigrationPhase.PREPARATION)

        # 2. 获取迁移状态
        status = manager.get_migration_status()
        self.assertIn("current_phase", status)
        self.assertIn("components", status)

        # 3. 测试组件详情获取
        component_name = list(plans.keys())[0]
        details = manager.get_component_details(component_name)
        self.assertIsNotNone(details)
        self.assertIn("plan", details)
        self.assertIn("status", details)

        # 4. 测试迁移适配器集成
        adapter = manager.migration_adapter
        adapter_status = adapter.get_migration_status()
        self.assertIn("strategy", adapter_status)
        self.assertIn("new_interface_available", adapter_status)

    def test_performance_comparison(self):
        """测试性能对比"""
        # 创建迁移配置
        config = MigrationConfig(
            strategy=MigrationStrategy.A_B_TESTING,
            rollout_percentage=0.5,
            enable_performance_tracking=True,
        )

        with patch("ui.adapters.data_access_migration_adapter.get_unified_ui_data_service"):
            adapter = DataAccessMigrationAdapter(config)

            # 模拟性能指标
            now = datetime.now()
            adapter.performance_metrics = [
                PerformanceMetrics("old", "get_data_overview", 0.15, True, None, now, "trace1"),
                PerformanceMetrics("new", "get_data_overview", 0.12, True, None, now, "trace2"),
                PerformanceMetrics("old", "get_symbol_status", 0.08, True, None, now, "trace3"),
                PerformanceMetrics("new", "get_symbol_status", 0.06, True, None, now, "trace4"),
            ]

            # 获取性能报告
            report = adapter.get_performance_report(hours=1)

            # 验证报告
            self.assertIn("method_statistics", report)
            self.assertIn("get_data_overview", report["method_statistics"])

            # 验证性能改进
            overview_stats = report["method_statistics"]["get_data_overview"]
            old_time = overview_stats["old_interface"]["avg_time"]
            new_time = overview_stats["new_interface"]["avg_time"]
            self.assertLess(new_time, old_time)  # 新接口应该更快


if __name__ == "__main__":
    # 运行测试
    unittest.main(verbosity=2)
