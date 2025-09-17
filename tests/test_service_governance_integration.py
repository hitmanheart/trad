#!/usr/bin/env python3
"""
服务治理集成测试

测试服务治理基础设施的集成功能，包括：
1. 服务治理基类功能
2. 服务工厂和注册机制
3. 健康监控器
4. 服务编排器
5. 适配器集成
6. 端到端服务治理流程
"""

import time
from typing import Any
from unittest.mock import Mock, patch

import pytest

from config.unified_config import UnifiedConfigManager
from core.audit import audit_logger
from core.governance.adapters.data_operation_service_adapter import DataOperationServiceAdapter
from core.governance.adapters.unified_data_downloader_adapter import UnifiedDataDownloaderAdapter
from core.governance.health_monitor import (
    HealthCheckStrategy,
    HealthMonitorConfig,
    ServiceHealthMonitor,
)
from core.governance.service_base import ServiceGovernanceBase, ServiceHealthStatus
from core.governance.service_factory import ServiceGovernanceFactory
from core.governance.service_orchestrator import (
    OrchestrationConfig,
    ServiceOrchestrator,
    ServiceState,
)


class MockService(ServiceGovernanceBase):
    """模拟服务用于测试"""

    def __init__(self, service_name: str, config_manager: UnifiedConfigManager = None):
        super().__init__(service_name, config_manager)
        self._running = False
        self._health_status = ServiceHealthStatus.HEALTHY
        self._should_fail = False
        self._initialization_count = 0
        self._shutdown_count = 0

    def _initialize_service(self) -> bool:
        """初始化服务"""
        self._initialization_count += 1
        if self._should_fail:
            raise Exception("模拟初始化失败")
        self._running = True
        return True

    def _perform_shutdown(self):
        """执行关闭逻辑"""
        self._shutdown_service()

    def _shutdown_service(self):
        """关闭服务"""
        # 只在服务运行时计数，避免重复关闭
        if self._running:
            self._shutdown_count += 1
            self._running = False

    def _check_service_health(self) -> dict[str, Any]:
        """检查服务健康状态"""
        if self._should_fail:
            return {
                "status": ServiceHealthStatus.UNHEALTHY,
                "details": {"error_message": "模拟服务故障"},
            }

        return {
            "status": self._health_status,
            "details": {
                "running": self._running,
                "initialization_count": self._initialization_count,
            },
        }

    def is_running(self) -> bool:
        """检查服务是否运行"""
        return self._running

    def start(self):
        """启动服务"""
        self.initialize()

    def stop(self):
        """停止服务"""
        self.shutdown()

    def set_should_fail(self, should_fail: bool):
        """设置是否应该失败"""
        self._should_fail = should_fail

    def set_health_status(self, status: ServiceHealthStatus):
        """设置健康状态"""
        self._health_status = status

    def _perform_health_check(self) -> dict[str, Any]:
        """执行具体的健康检查逻辑"""
        return self._check_service_health()


class TestServiceGovernanceBase:
    """服务治理基类测试"""

    def test_service_initialization(self):
        """测试服务初始化"""
        service = MockService("test_service")

        # 测试初始化
        assert service.initialize() is True
        assert service.is_initialized() is True
        assert service._initialization_count == 1

        # 重复初始化应该被忽略
        assert service.initialize() is True
        assert service._initialization_count == 1

    def test_service_shutdown(self):
        """测试服务关闭"""
        service = MockService("test_service")
        service.initialize()

        # 测试关闭
        service.shutdown()
        assert service.is_initialized() is False
        assert service._shutdown_count == 1

        # 重复关闭应该被忽略
        service.shutdown()
        assert service._shutdown_count == 1

    def test_service_health_check(self):
        """测试服务健康检查"""
        service = MockService("test_service")
        service.initialize()

        # 测试健康状态
        health_info = service.check_health()
        assert health_info["status"] == ServiceHealthStatus.HEALTHY
        assert health_info["details"]["running"] is True

        # 测试故障状态
        service.set_should_fail(True)
        health_info = service.check_health()
        assert health_info["status"] == ServiceHealthStatus.UNHEALTHY
        assert "error_message" in health_info["details"]

    def test_service_configuration(self):
        """测试服务配置管理"""
        config_manager = Mock(spec=UnifiedConfigManager)
        config_manager.get_config.return_value = "test_value"

        service = MockService("test_service", config_manager)

        # 测试配置获取
        config = service.get_config_value("test_section")
        assert config == "test_value"

    def test_service_audit_logging(self):
        """测试服务审计日志"""
        with patch.object(audit_logger, "log") as mock_audit:
            service = MockService("test_service")

            # 测试审计日志记录
            service.audit_operation("test_event", data={"key": "value"})

            # 检查调用次数：初始化时1次 + audit_operation时1次 = 2次
            assert mock_audit.call_count == 2
            # 检查最后一次调用的参数
            call_args = mock_audit.call_args
            assert "test_service_operation" in call_args[1]["stage"]
            assert call_args[1]["event"] == "operation_completed"


class TestServiceFactory:
    """服务工厂测试"""

    def test_service_registration(self):
        """测试服务注册"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")

        # 测试服务注册
        factory.register_service(service)
        assert "test_service" in factory.list_services()
        assert factory.get_service("test_service") is service

    def test_service_creation_with_config(self):
        """测试带配置的服务创建"""
        config_manager = Mock(spec=UnifiedConfigManager)
        config_manager.get_config.return_value = {}
        factory = ServiceGovernanceFactory(config_manager=config_manager)

        # 测试服务创建
        service = factory.create_service(MockService, "test_service", {"param": "value"})

        assert service is not None
        assert service.service_name == "test_service"
        assert "test_service" in factory.list_services()

    def test_service_unregistration(self):
        """测试服务注销"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")

        factory.register_service(service)
        assert "test_service" in factory.list_services()

        # 测试服务注销
        factory.unregister_service("test_service")
        assert "test_service" not in factory.list_services()
        assert factory.get_service("test_service") is None


class TestHealthMonitor:
    """健康监控器测试"""

    def test_health_monitor_initialization(self):
        """测试健康监控器初始化"""
        factory = ServiceGovernanceFactory()
        config = HealthMonitorConfig(check_interval=1, strategy=HealthCheckStrategy.BASIC)

        monitor = ServiceHealthMonitor(factory, config)

        assert monitor.config.check_interval == 1
        assert monitor.config.strategy == HealthCheckStrategy.BASIC

    def test_health_check_execution(self):
        """测试健康检查执行"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")
        factory.register_service(service)
        service.initialize()

        config = HealthMonitorConfig(check_interval=1)
        monitor = ServiceHealthMonitor(factory, config)

        # 执行单次健康检查
        monitor._perform_health_checks()

        # 验证健康历史记录
        history = monitor.get_service_health_history("test_service")
        assert len(history) == 1
        assert history[0]["status"] == ServiceHealthStatus.HEALTHY

    def test_health_monitor_recovery(self):
        """测试健康监控自动恢复"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")
        factory.register_service(service)
        service.initialize()

        config = HealthMonitorConfig(check_interval=1, enable_auto_recovery=True, alert_threshold=1)
        monitor = ServiceHealthMonitor(factory, config)

        # 模拟服务故障
        service.set_should_fail(True)

        # 执行健康检查，但不触发自动恢复
        config_no_recovery = HealthMonitorConfig(
            check_interval=1, enable_auto_recovery=False, alert_threshold=1
        )
        monitor_no_recovery = ServiceHealthMonitor(factory, config_no_recovery)
        monitor_no_recovery._perform_health_checks()

        # 验证失败计数
        summary = monitor_no_recovery.get_health_summary()
        assert summary["services_with_failures"] == 1

        # 现在测试自动恢复
        monitor._perform_health_checks()

        # 验证恢复尝试次数
        summary_after_recovery = monitor.get_health_summary()
        assert summary_after_recovery["monitor_metrics"]["recovery_attempts"] == 1

    def test_custom_recovery_action(self):
        """测试自定义恢复动作"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")
        factory.register_service(service)

        monitor = ServiceHealthMonitor(factory)

        # 注册自定义恢复动作
        recovery_called = False

        def custom_recovery(service_name: str) -> bool:
            nonlocal recovery_called
            recovery_called = True
            return True

        monitor.register_custom_recovery_action("test_service", custom_recovery)

        # 验证自定义恢复动作已注册
        assert "test_service" in monitor._custom_recovery_actions


class TestServiceOrchestrator:
    """服务编排器测试"""

    def test_orchestrator_initialization(self):
        """测试编排器初始化"""
        factory = ServiceGovernanceFactory()
        config = OrchestrationConfig(max_concurrent_tasks=5)

        orchestrator = ServiceOrchestrator(factory, config)

        assert orchestrator.config.max_concurrent_tasks == 5
        assert orchestrator._health_monitor is not None

    def test_service_dependency_registration(self):
        """测试服务依赖关系注册"""
        factory = ServiceGovernanceFactory()
        orchestrator = ServiceOrchestrator(factory)

        # 注册服务依赖
        orchestrator.register_service_dependency(
            "service_b", ["service_a"], required=True, timeout=300
        )

        # 验证依赖关系
        assert "service_b" in orchestrator._service_dependencies
        dependency = orchestrator._service_dependencies["service_b"]
        assert dependency.depends_on == ["service_a"]
        assert dependency.required is True

    def test_service_start_order_calculation(self):
        """测试服务启动顺序计算"""
        factory = ServiceGovernanceFactory()
        orchestrator = ServiceOrchestrator(factory)

        # 注册服务依赖关系
        orchestrator.register_service_dependency("service_c", ["service_b"])
        orchestrator.register_service_dependency("service_b", ["service_a"])
        orchestrator.register_service_dependency("service_a", [])

        # 验证启动顺序
        expected_order = ["service_a", "service_b", "service_c"]
        assert orchestrator._service_start_order == expected_order

    def test_service_start_task(self):
        """测试服务启动任务"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")
        factory.register_service(service)

        orchestrator = ServiceOrchestrator(factory)

        # 启动服务
        task_id = orchestrator.start_service("test_service", wait_for_dependencies=False)

        assert task_id is not None
        assert task_id.startswith("task_")

        # 验证任务状态
        task_status = orchestrator.get_task_status(task_id)
        assert task_status is not None
        assert task_status["service_name"] == "test_service"
        assert task_status["action"] == "start"

    def test_service_stop_task(self):
        """测试服务停止任务"""
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")
        factory.register_service(service)
        service.initialize()

        orchestrator = ServiceOrchestrator(factory)

        # 停止服务
        task_id = orchestrator.stop_service("test_service")

        assert task_id is not None

        # 验证任务状态
        task_status = orchestrator.get_task_status(task_id)
        assert task_status is not None
        assert task_status["action"] == "stop"

    def test_batch_service_operations(self):
        """测试批量服务操作"""
        factory = ServiceGovernanceFactory()

        # 创建多个服务
        services = []
        for i in range(3):
            service = MockService(f"service_{i}")
            factory.register_service(service)
            services.append(service)

        orchestrator = ServiceOrchestrator(factory)

        # 批量启动服务
        task_ids = orchestrator.start_all_services()

        assert len(task_ids) == 3

        # 验证所有任务都已创建
        for task_id in task_ids:
            task_status = orchestrator.get_task_status(task_id)
            assert task_status is not None

    def test_orchestration_status(self):
        """测试编排状态获取"""
        factory = ServiceGovernanceFactory()
        orchestrator = ServiceOrchestrator(factory)

        status = orchestrator.get_orchestration_status()

        assert "orchestrator_running" in status
        assert "health_monitor_enabled" in status
        assert "service_states" in status
        assert "orchestration_metrics" in status


class TestServiceAdapters:
    """服务适配器测试"""

    def test_unified_data_downloader_adapter(self):
        """测试统一数据下载器适配器"""
        config_manager = Mock(spec=UnifiedConfigManager)
        config_manager.get_config.return_value = None

        # 创建适配器
        adapter = UnifiedDataDownloaderAdapter(
            service_name="test_downloader", config_manager=config_manager
        )

        # 测试初始化
        assert adapter.initialize() is True
        assert adapter.is_initialized() is True

        # 测试配置获取
        config_value = adapter.get_config_value("test_section")
        assert config_value is None

        # 测试健康检查
        health_info = adapter.check_health()
        assert "status" in health_info
        assert "details" in health_info

    def test_data_operation_service_adapter(self):
        """测试数据操作服务适配器"""
        config_manager = Mock(spec=UnifiedConfigManager)
        config_manager.get_config.return_value = None

        # 创建适配器
        adapter = DataOperationServiceAdapter(
            service_name="test_data_operation", config_manager=config_manager
        )

        # 测试初始化
        assert adapter.initialize() is True

        # 测试配置获取
        config_value = adapter.get_config_value("test_section")
        assert config_value is None

        # 测试健康检查
        health_info = adapter.check_health()
        assert "status" in health_info


class TestEndToEndIntegration:
    """端到端集成测试"""

    def test_complete_service_lifecycle(self):
        """测试完整的服务生命周期"""
        # 创建服务工厂
        config_manager = Mock(spec=UnifiedConfigManager)
        config_manager.get_config.return_value = {}
        factory = ServiceGovernanceFactory(config_manager=config_manager)

        # 创建服务
        service_a = MockService("service_a")
        service_b = MockService("service_b")

        factory.register_service(service_a)
        factory.register_service(service_b)

        # 创建编排器
        orchestrator = ServiceOrchestrator(factory, enable_health_monitor=False)

        # 注册依赖关系
        orchestrator.register_service_dependency("service_b", ["service_a"])

        # 启动编排器
        orchestrator.start()

        try:
            # 启动所有服务
            task_ids = orchestrator.start_all_services()

            # 等待任务完成
            time.sleep(2)

            # 验证服务状态
            assert orchestrator.get_service_state("service_a") == ServiceState.RUNNING
            assert orchestrator.get_service_state("service_b") == ServiceState.RUNNING

            # 停止所有服务
            stop_task_ids = orchestrator.stop_all_services()

            # 等待停止完成
            time.sleep(2)

            # 验证服务已停止
            assert orchestrator.get_service_state("service_a") == ServiceState.STOPPED
            assert orchestrator.get_service_state("service_b") == ServiceState.STOPPED

        finally:
            # 停止编排器
            orchestrator.stop()

    def test_health_monitoring_integration(self):
        """测试健康监控集成"""
        # 创建服务工厂
        factory = ServiceGovernanceFactory()
        service = MockService("test_service")
        factory.register_service(service)
        service.initialize()

        # 创建健康监控配置
        health_config = HealthMonitorConfig(
            check_interval=1, enable_auto_recovery=True, alert_threshold=1
        )

        # 创建编排器（包含健康监控）
        orchestrator = ServiceOrchestrator(factory, enable_health_monitor=True)
        orchestrator._health_monitor.config = health_config

        # 启动编排器
        orchestrator.start()

        try:
            # 等待健康检查执行
            time.sleep(2)

            # 获取健康监控摘要
            health_summary = orchestrator.get_health_monitor().get_health_summary()

            assert health_summary["monitor_status"] == "running"
            assert health_summary["total_services"] >= 1

            # 模拟服务故障
            service.set_should_fail(True)

            # 等待故障检测和恢复
            time.sleep(3)

            # 验证故障被检测到
            updated_summary = orchestrator.get_health_monitor().get_health_summary()
            assert updated_summary["services_with_failures"] >= 1

        finally:
            # 停止编排器
            orchestrator.stop()

    def test_service_governance_with_real_adapters(self):
        """测试真实适配器的服务治理"""
        # 模拟真实服务
        mock_downloader = Mock()
        mock_downloader.check_health.return_value = {"status": "healthy"}
        mock_downloader.get_config.return_value = {}

        mock_operation_service = Mock()
        mock_operation_service.check_health.return_value = {"status": "healthy"}

        config_manager = Mock(spec=UnifiedConfigManager)
        config_manager.get_config.return_value = {}

        # 创建适配器
        downloader_adapter = UnifiedDataDownloaderAdapter(
            service_name="test_downloader", config_manager=config_manager
        )
        # 初始化下载器适配器
        downloader_adapter.initialize()

        operation_adapter = DataOperationServiceAdapter(
            service_name="test_operation", config_manager=config_manager
        )
        # 初始化操作服务适配器
        operation_adapter.initialize()

        # 创建服务工厂并注册适配器
        factory = ServiceGovernanceFactory(config_manager=config_manager)
        factory.register_service(downloader_adapter)
        factory.register_service(operation_adapter)

        # 创建编排器
        orchestrator = ServiceOrchestrator(factory)

        # 注册服务依赖
        orchestrator.register_service_dependency("test_operation", ["test_downloader"])

        # 启动编排器
        orchestrator.start()

        try:
            # 启动服务
            task_ids = orchestrator.start_all_services()

            # 等待启动完成
            time.sleep(2)

            # 验证服务状态
            status = orchestrator.get_orchestration_status()
            assert len(status["service_states"]) == 2

            # 验证适配器功能
            assert downloader_adapter.is_initialized()
            assert operation_adapter.is_initialized()

            # 测试健康检查
            downloader_health = downloader_adapter.check_health()
            operation_health = operation_adapter.check_health()

            assert "status" in downloader_health
            assert "status" in operation_health

        finally:
            # 停止编排器
            orchestrator.stop()


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v", "--tb=short"])
