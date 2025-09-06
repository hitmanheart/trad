"""UI基类架构单元测试

测试ServiceRegistry、BasePage、BaseComponent和ServiceMixin的功能。
"""

from unittest.mock import MagicMock, patch

from ui.base import (
    BaseComponent,
    BasePage,
    ServiceMixin,
    ServiceRegistry,
    get_service_registry,
)


class TestServiceRegistry:
    """ServiceRegistry类的单元测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def test_registry_creation(self):
        """测试服务注册表创建"""
        registry1 = ServiceRegistry()
        registry2 = ServiceRegistry()
        # ServiceRegistry不是单例，每次创建都是新实例
        assert registry1 is not registry2, "ServiceRegistry不是单例模式"

    def test_global_registry_singleton(self):
        """测试全局服务注册表单例模式"""
        registry1 = get_service_registry()
        registry2 = get_service_registry()
        assert registry1 is registry2, "全局服务注册表应该是单例"

    def test_register_and_get_service(self):
        """测试服务注册和获取"""
        registry = ServiceRegistry()

        # 创建模拟服务
        mock_service = MagicMock()
        mock_service.__class__.__name__ = "TestService"

        # 注册服务
        registry.register_service("test_service", mock_service)

        # 获取服务
        retrieved_service = registry.get_service("test_service")
        assert retrieved_service is mock_service

    def test_get_nonexistent_service(self):
        """测试获取不存在的服务"""
        registry = ServiceRegistry()

        # 获取不存在的服务应该返回None
        result = registry.get_service("nonexistent_service")
        assert result is None

    def test_has_service(self):
        """测试检查服务是否存在"""
        registry = ServiceRegistry()

        # 注册服务
        mock_service = MagicMock()
        registry.register_service("test_service", mock_service)

        # 检查存在的服务
        assert registry.has_service("test_service") is True

        # 检查不存在的服务
        assert registry.has_service("nonexistent_service") is False

    def test_clear_services(self):
        """测试清空服务"""
        registry = ServiceRegistry()

        # 注册服务
        mock_service = MagicMock()
        registry.register_service("test_service", mock_service)

        # 清空服务
        registry.clear_services()

        # 验证服务已被清空
        assert registry.has_service("test_service") is False


class TestPage(BasePage):
    """测试用的具体页面实现"""

    def render(self):
        """实现抽象方法"""
        pass


class TestComponent(BaseComponent):
    """测试用的具体组件实现"""

    def render(self):
        """实现抽象方法"""
        return "test_component_rendered"


class TestBasePage:
    """BasePage类的单元测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    @patch("streamlit.title")
    def test_page_initialization(self, mock_title):
        """测试页面初始化"""
        page = TestPage(title="测试页面")

        assert page.title == "测试页面"
        assert page._service_registry is not None
        assert isinstance(page._service_registry, ServiceRegistry)

    @patch("streamlit.title")
    def test_get_service(self, mock_title):
        """测试获取服务"""
        page = TestPage(title="测试页面")

        # 注册服务
        mock_service = MagicMock()
        page._service_registry.register_service("test_service", mock_service)

        # 获取服务
        retrieved_service = page._get_service("test_service")
        assert retrieved_service is mock_service

    @patch("streamlit.title")
    def test_register_service(self, mock_title):
        """测试注册服务"""
        page = TestPage(title="测试页面")

        # 注册服务
        mock_service = MagicMock()
        page._register_service("test_service", mock_service)

        # 验证服务已注册
        assert page._has_service("test_service") is True
        assert page._get_service("test_service") is mock_service

    @patch("streamlit.title")
    def test_render_method(self, mock_title):
        """测试渲染方法"""
        page = TestPage(title="测试页面")

        # 调用run方法（会调用render并设置标题）
        page.run()

        # 验证标题被调用
        mock_title.assert_called_once_with("测试页面")


class TestBaseComponent:
    """BaseComponent类的单元测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def test_component_initialization(self):
        """测试组件初始化"""
        component = TestComponent()

        assert hasattr(component, "_service_registry")
        assert component._service_registry is not None

    def test_get_service(self):
        """测试获取服务"""
        component = TestComponent()

        # 注册服务
        mock_service = MagicMock()
        component._service_registry.register_service("test_service", mock_service)

        # 获取服务
        retrieved_service = component._get_service("test_service")
        assert retrieved_service is mock_service

    def test_register_service(self):
        """测试注册服务"""
        component = TestComponent()

        # 注册服务
        mock_service = MagicMock()
        component._service_registry.register_service("test_service", mock_service)

        # 验证服务已注册
        assert component._service_registry.has_service("test_service") is True
        assert component._get_service("test_service") is mock_service

    def test_render_method(self):
        """测试渲染方法"""
        component = TestComponent()

        # 测试render方法
        result = component.render()
        assert result == "test_component_rendered"

        # 测试组件ID设置
        assert component.component_id == "testcomponent"


class TestMixinClass(ServiceMixin):
    """用于测试ServiceMixin的测试类"""

    pass


class TestServiceMixin:
    """ServiceMixin类的单元测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def test_mixin_initialization(self):
        """测试混入类初始化"""
        mixin = ServiceMixin()

        assert hasattr(mixin, "_service_registry")
        assert mixin._service_registry is not None

    def test_get_service(self):
        """测试获取服务"""
        mixin = ServiceMixin()

        # 注册服务
        mock_service = MagicMock()
        mixin._service_registry.register_service("test_service", mock_service)

        # 获取服务
        retrieved_service = mixin._get_service("test_service")
        assert retrieved_service is mock_service

    def test_register_service(self):
        """测试注册服务"""
        mixin = ServiceMixin()

        # 注册服务
        mock_service = MagicMock()
        mixin._register_service("test_service", mock_service)

        # 验证服务已注册
        assert mixin._has_service("test_service") is True
        assert mixin._get_service("test_service") is mock_service


class TestIntegration:
    """集成测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 重置服务注册表
        ServiceRegistry._instance = None
        ServiceRegistry._services = {}

    def test_service_sharing_between_components(self):
        """测试组件间服务共享"""
        page = TestPage()
        component = TestComponent()
        mixin = TestMixinClass()

        # 在页面中注册服务
        mock_service = MagicMock()
        page._service_registry.register_service("shared_service", mock_service)

        # 验证组件和混入类都能访问同一个服务
        assert component._service_registry.get_service("shared_service") is mock_service
        assert mixin._service_registry.get_service("shared_service") is mock_service

        # 验证它们使用的是同一个注册表实例
        assert page._service_registry is component._service_registry
        assert page._service_registry is mixin._service_registry
