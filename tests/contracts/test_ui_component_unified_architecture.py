"""
统一UI组件架构契约测试

验证所有UI组件是否正确实现了统一架构接口：
- IUIComponent接口实现
- ComponentMetadata元数据
- RenderContext上下文渲染
- 依赖注入支持
"""

from collections.abc import Generator
from typing import TypeAlias

import pytest

from share.interfaces.i_ui_component import IUIComponent
from share.types.ui_types import ComponentMetadata, ComponentStatus, RenderContext
from zinfra.di.container import Container
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)
from zui.base.ui_base import BaseUIComponent
from zui.components.catalog_data_status_display import CatalogDataStatusDisplay
from zui.components.data_management.data_operations import DataOperationsComponent
from zui.components.data_management.data_overview import DataOverviewComponent
from zui.components.data_management.data_statistics import DataStatisticsComponent

ComponentClass: TypeAlias = (
    type[DataOperationsComponent]
    | type[DataOverviewComponent]
    | type[DataStatisticsComponent]
    | type[CatalogDataStatusDisplay]
)


@pytest.fixture(autouse=True)
def _configure_component_di_container() -> Generator[None, None, None]:
    """Provide the explicit composition root required by UI component construction."""
    container = Container()
    configure_web_performance_container(lambda: container)
    try:
        yield
    finally:
        clear_configured_web_performance_container_for_tests()


class TestUIComponentUnifiedArchitecture:
    """统一UI组件架构契约测试"""

    @pytest.fixture
    def sample_metadata(self) -> ComponentMetadata:
        """创建示例组件元数据"""
        return ComponentMetadata(
            name="test_component",
            display_name="测试组件",
            description="用于测试的组件",
            version="1.0.0",
            dependencies=[],
        )

    @pytest.fixture
    def sample_context(self) -> RenderContext:
        """创建示例渲染上下文"""
        return RenderContext(
            page_name="test_page", user_id="test_user", session_data={"test_key": "test_value"}
        )

    def test_base_ui_component_implements_interface(self) -> None:
        """测试BaseUIComponent实现了IUIComponent接口"""
        assert issubclass(BaseUIComponent, IUIComponent)

    def test_component_metadata_creation(self, sample_metadata: ComponentMetadata) -> None:
        """测试组件元数据创建"""
        assert sample_metadata.name == "test_component"
        assert sample_metadata.display_name == "测试组件"
        assert sample_metadata.description == "用于测试的组件"
        assert sample_metadata.version == "1.0.0"
        assert sample_metadata.dependencies == []
        assert sample_metadata.status == ComponentStatus.INACTIVE

    def test_render_context_creation(self, sample_context: RenderContext) -> None:
        """测试渲染上下文创建"""
        assert sample_context.page_name == "test_page"
        assert sample_context.user_id == "test_user"
        assert sample_context.session_data == {"test_key": "test_value"}

    @pytest.mark.parametrize(
        "component_class",
        [
            DataOperationsComponent,
            DataOverviewComponent,
            DataStatisticsComponent,
            CatalogDataStatusDisplay,
        ],
    )
    def test_components_implement_interface(self, component_class: ComponentClass) -> None:
        """测试所有组件都实现了IUIComponent接口"""
        assert issubclass(component_class, IUIComponent)

        # 测试无参数构造函数
        component = component_class()
        assert isinstance(component, IUIComponent)

        # 测试必需的属性和方法存在
        assert hasattr(component, "metadata")
        assert hasattr(component, "status")
        assert hasattr(component, "render")
        assert hasattr(component, "validate_dependencies")
        assert hasattr(component, "inject_service")
        assert hasattr(component, "get_service")
        assert hasattr(component, "activate")
        assert hasattr(component, "deactivate")

    @pytest.mark.parametrize(
        "component_class",
        [
            DataOperationsComponent,
            DataOverviewComponent,
            DataStatisticsComponent,
            CatalogDataStatusDisplay,
        ],
    )
    def test_components_metadata_consistency(self, component_class: ComponentClass) -> None:
        """测试组件元数据一致性"""
        component = component_class()
        metadata = component.metadata

        # 验证元数据类
        assert isinstance(metadata, ComponentMetadata)

        # 验证必需字段
        assert metadata.name is not None
        assert metadata.display_name is not None
        assert metadata.description is not None
        assert metadata.version is not None
        assert isinstance(metadata.dependencies, list)
        assert isinstance(metadata.status, ComponentStatus)

    @pytest.mark.parametrize(
        "component_class",
        [
            DataOperationsComponent,
            DataOverviewComponent,
            DataStatisticsComponent,
            CatalogDataStatusDisplay,
        ],
    )
    def test_components_render_contract(
        self,
        component_class: ComponentClass,
        sample_context: RenderContext,
    ) -> None:
        """测试组件渲染契约"""
        component = component_class()

        # 测试传统渲染（向后兼容）
        result_legacy = component.render()
        assert result_legacy is not None

        # 测试上下文渲染
        result_context = component.render(sample_context)
        assert result_context is not None

        # 验证返回结果结构
        if isinstance(result_context, dict):
            assert "status" in result_context
            assert result_context["status"] in ["success", "error"]

    @pytest.mark.parametrize(
        "component_class",
        [
            DataOperationsComponent,
            DataOverviewComponent,
            DataStatisticsComponent,
            CatalogDataStatusDisplay,
        ],
    )
    def test_components_dependency_validation(self, component_class: ComponentClass) -> None:
        """测试组件依赖验证"""
        component = component_class()

        # 测试依赖验证方法存在且可调用
        result = component.validate_dependencies()
        assert isinstance(result, bool)

    @pytest.mark.parametrize(
        "component_class",
        [
            DataOperationsComponent,
            DataOverviewComponent,
            DataStatisticsComponent,
            CatalogDataStatusDisplay,
        ],
    )
    def test_components_service_injection(self, component_class: ComponentClass) -> None:
        """测试组件服务注入"""
        component = component_class()

        # 测试服务注入方法存在
        assert callable(component.inject_service)
        assert callable(component.get_service)

        # 测试注入和获取服务
        test_service = {"test": "service"}
        component.inject_service("test_service", test_service)
        retrieved_service = component.get_service("test_service")
        assert retrieved_service == test_service

    @pytest.mark.parametrize(
        "component_class",
        [
            DataOperationsComponent,
            DataOverviewComponent,
            DataStatisticsComponent,
            CatalogDataStatusDisplay,
        ],
    )
    def test_components_activation_contract(self, component_class: ComponentClass) -> None:
        """测试组件激活契约"""
        component = component_class()

        # 测试初始状态
        assert component.status == ComponentStatus.INACTIVE

        # 为声明的依赖注入占位服务，确保激活语义遵循“依赖满足后方可激活”
        for dep in getattr(getattr(component, "metadata", None), "dependencies", []):
            if hasattr(component, "inject_service"):
                component.inject_service(dep, object())

        # 测试激活
        component.activate()
        assert component.status == ComponentStatus.ACTIVE

        # 测试去激活
        component.deactivate()
        assert component.status == ComponentStatus.INACTIVE

    def test_backward_compatibility(self) -> None:
        """测试向后兼容性"""
        # 测试旧版本构造函数调用方式仍然有效
        component = DataOperationsComponent()

        # 测试旧版本渲染方式仍然有效
        result = component.render()
        assert result is not None

        # 测试组件基本功能正常
        assert component.validate_dependencies() is not None
