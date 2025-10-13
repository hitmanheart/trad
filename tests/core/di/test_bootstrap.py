"""引导模块单元测试

测试bootstrap模块的功能，包括容器初始化和配置�?"""

from unittest.mock import Mock, patch

from zinfra.di.bootstrap import bootstrap_container, get_container, reset_container
from zinfra.di.container import Container


class TestBootstrap:
    """引导模块测试�?""

    def setup_method(self):
        """测试前置设置"""
        # 重置全局状�?        reset_container()

    def teardown_method(self):
        """测试后置清理"""
        # 重置全局状�?        reset_container()

    def test_get_container(self):
        """测试获取容器"""
        # 第一次获取容�?        container1 = get_container()

        # 验证返回类型
        assert isinstance(container1, Container)

        # 第二次获取容�?        container2 = get_container()

        # 验证是同一个实例（单例�?        assert container1 is container2

    def test_reset_container(self):
        """测试重置容器"""
        # 获取原始容器
        original_container = get_container()

        # 重置容器
        reset_container()

        # 获取新容�?        new_container = get_container()

        # 验证是不同的实例
        assert original_container is not new_container

    def test_bootstrap_container(self):
        """测试引导容器初始�?""
        # 重置容器
        reset_container()

        # 引导容器初始�?        container = bootstrap_container()

        # 验证返回类型
        assert isinstance(container, Container)

        # 验证和get_container返回的是同一个实�?        assert container is get_container()

    def test_initialize_services(self):
        """测试初始化服�?""
        from zinfra.di.bootstrap import initialize_services

        # 初始化服�?        container = initialize_services()

        # 验证返回类型
        assert isinstance(container, Container)

    def test_get_initialized_container_when_not_initialized(self):
        """测试获取已初始化容器（未初始化时�?""
        # 重置容器
        reset_container()

        with patch("zinfra.di.bootstrap.initialize_services") as mock_initialize:
            mock_container = Mock(spec=Container)
            mock_initialize.return_value = mock_container

            from zinfra.di.bootstrap import get_initialized_container

            # 获取已初始化容器
            container = get_initialized_container()

            # 验证初始化方法被调用
            mock_initialize.assert_called_once()

            # 验证返回�?            assert container == mock_container

    def test_get_initialized_container_when_already_initialized(self):
        """测试获取已初始化容器（已初始化时�?""
        with patch("zinfra.di.bootstrap.initialize_services") as mock_initialize:
            from zinfra.di.bootstrap import _container_cache, get_initialized_container

            # 设置缓存
            mock_container = Mock(spec=Container)
            _container_cache["initialized"] = mock_container

            # 获取已初始化容器
            container = get_initialized_container()

            # 验证初始化方法没有被调用
            mock_initialize.assert_not_called()

            # 验证返回�?            assert container == mock_container

    def test_register_data_catalog_services(self):
        """测试注册数据目录服务"""
        from zinfra.di.bootstrap import register_data_catalog_services

        # 注册数据目录服务
        register_data_catalog_services()

        # 注意：这个测试实际上没有验证很多东西，因为当前实现是空的
        # 但它确保了函数可以被调用而不会出�?
    def test_container_cache_behavior(self):
        """测试容器缓存行为"""
        from zinfra.di.bootstrap import _container_cache

        # 重置缓存
        _container_cache.clear()

        # 验证缓存为空
        assert "initialized" not in _container_cache

        with patch("zinfra.di.bootstrap.register_data_catalog_services"):
            from zinfra.di.bootstrap import get_initialized_container

            # 获取已初始化容器
            container = get_initialized_container()

            # 验证缓存已设�?            assert "initialized" in _container_cache
            assert _container_cache["initialized"] == container
