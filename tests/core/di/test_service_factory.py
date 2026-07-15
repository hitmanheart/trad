"""服务治理 registry 单元测试。"""

from unittest.mock import Mock

from zservices.governance.service_factory import ServiceGovernanceFactory


class TestServiceGovernanceFactory:
    """ServiceGovernanceFactory测试类"""

    def setup_method(self) -> None:
        """测试前置设置"""
        # 创建服务工厂
        self.service_factory = ServiceGovernanceFactory()

    def teardown_method(self) -> None:
        """测试后置清理"""
        pass

    def test_register_service(self) -> None:
        """测试注册服务"""
        service_instance = Mock()
        service_instance.service_name = "test_service"

        # 测试注册服务
        self.service_factory.register_service(service_instance)

        # 验证注册成功（通过获取服务验证）
        result = self.service_factory.get_service("test_service")
        assert result is service_instance

    def test_list_services(self) -> None:
        """测试列出服务"""
        # 测试列出服务
        result = self.service_factory.list_services()

        # 验证返回列表
        assert isinstance(result, list)

    def test_generic_creation_apis_are_not_exposed(self) -> None:
        """治理 factory 只管理已登记 adapter，不构造应用服务。"""
        for api_name in (
            "create_service",
            "get_service_instance",
            "create_unified_data_downloader_adapter",
            "create_data_operation_service_adapter",
            "create_data_orchestrator_adapter",
        ):
            assert not hasattr(self.service_factory, api_name)


# 测试便利函数（保持向后兼容）
class TestBackwardCompatibility:
    """向后兼容性测试类"""

    def setup_method(self) -> None:
        """测试前置设置"""
        pass

    def test_service_factory_compatibility(self) -> None:
        """测试服务工厂兼容性"""
        # 测试可以创建服务工厂实例
        factory = ServiceGovernanceFactory()

        # 验证治理 factory 可直接构造
        assert isinstance(factory, ServiceGovernanceFactory)

    def test_service_registration_compatibility(self) -> None:
        """测试服务注册兼容性"""
        factory = ServiceGovernanceFactory()

        # 测试注册服务
        service_instance = Mock()
        service_instance.service_name = "test_service"
        factory.register_service(service_instance)

        # 验证注册成功（通过获取服务验证）
        result = factory.get_service("test_service")
        assert result is service_instance
