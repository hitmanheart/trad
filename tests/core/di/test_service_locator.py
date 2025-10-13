"""服务定位器单元测�?
测试ServiceLocator类的功能，包括服务获取、缓存和错误处理�?"""

from unittest.mock import Mock, patch

from zinfra.di.container import Container
from zinfra.di.service_locator import ServiceLocator


class TestServiceLocator:
    """ServiceLocator测试�?""

    def setup_method(self):
        """测试前置设置"""
        # 创建Mock容器
        self.mock_container = Mock(spec=Container)

        # 创建ServiceLocator实例
        self.service_locator = ServiceLocator(self.mock_container)

    def test_init(self):
        """测试初始�?""
        # 验证容器已正确设�?        assert hasattr(self.service_locator, "_container")
        assert self.service_locator._container == self.mock_container

        # 验证缓存已设�?        assert hasattr(self.service_locator, "_cache")

    def test_get_service(self):
        """测试获取服务"""
        # 创建Mock服务
        mock_service = Mock()
        self.mock_container.resolve.return_value = mock_service

        # 获取服务
        service = self.service_locator.get(str, "test_service")

        # 验证返回�?        assert service == mock_service

        # 验证容器的resolve方法被调�?        self.mock_container.resolve.assert_called_once_with(str, "test_service")

    def test_try_get_service_success(self):
        """测试尝试获取服务（成功）"""
        # 创建Mock服务
        mock_service = Mock()
        self.mock_container.resolve.return_value = mock_service

        # 尝试获取服务
        service = self.service_locator.try_get(str, "test_service")

        # 验证返回�?        assert service == mock_service

        # 验证容器的resolve方法被调�?        self.mock_container.resolve.assert_called_once_with(str, "test_service")

    def test_try_get_service_failure(self):
        """测试尝试获取服务（失败）"""
        # 设置容器抛出异常
        self.mock_container.resolve.side_effect = Exception("Service not found")

        # 尝试获取服务应该返回None
        service = self.service_locator.try_get(str, "test_service")

        # 验证返回�?        assert service is None

        # 验证容器的resolve方法被调�?        self.mock_container.resolve.assert_called_once_with(str, "test_service")

    def test_is_registered(self):
        """测试服务注册检�?""
        # 设置容器返回�?        self.mock_container.is_registered.return_value = True

        # 检查服务是否已注册
        result = self.service_locator.is_registered(str, "test_service")

        # 验证返回�?        assert result is True

        # 验证容器的is_registered方法被调�?        self.mock_container.is_registered.assert_called_once_with(str, "test_service")

    def test_get_cached_service_first_time(self):
        """测试首次获取缓存服务"""
        # 创建Mock服务
        mock_service = Mock()
        self.mock_container.resolve.return_value = mock_service

        # 获取缓存服务
        service = self.service_locator.get_cached(str, "test_service")

        # 验证返回�?        assert service == mock_service

        # 验证容器的resolve方法被调�?        self.mock_container.resolve.assert_called_once_with(str, "test_service")

        # 验证服务已被缓存
        key = self.service_locator._get_service_key(str, "test_service")
        assert key in self.service_locator._cache
        assert self.service_locator._cache[key] == mock_service

    def test_get_cached_service_from_cache(self):
        """测试从缓存获取服�?""
        # 创建Mock缓存服务
        mock_cached_service = Mock()

        # 预先设置缓存
        key = self.service_locator._get_service_key(str, "test_service")
        self.service_locator._cache[key] = mock_cached_service

        # 获取缓存服务
        service = self.service_locator.get_cached(str, "test_service")

        # 验证返回�?        assert service == mock_cached_service

        # 验证容器的resolve方法没有被调�?        self.mock_container.resolve.assert_not_called()

    def test_clear_cache(self):
        """测试清空缓存"""
        # 预先设置一些缓存数�?        self.service_locator._cache["test_key"] = Mock()

        # 调用清空缓存方法
        self.service_locator.clear_cache()

        # 验证缓存已被清空
        assert len(self.service_locator._cache) == 0


# 测试便利函数
class TestConvenienceFunctions:
    """便利函数测试�?""

    def test_get_service_function(self):
        """测试获取服务便利函数"""
        with patch("zinfra.di.service_locator.get_service_locator") as mock_get_locator:
            mock_locator = Mock()
            mock_get_locator.return_value = mock_locator

            # 调用便利函数
            from zinfra.di.service_locator import get_service

            get_service(str, "test_service")

            # 验证定位器的get方法被调�?            mock_locator.get.assert_called_once_with(str, "test_service")

    def test_try_get_service_function(self):
        """测试尝试获取服务便利函数"""
        with patch("zinfra.di.service_locator.get_service_locator") as mock_get_locator:
            mock_locator = Mock()
            mock_get_locator.return_value = mock_locator

            # 调用便利函数
            from zinfra.di.service_locator import try_get_service

            try_get_service(str, "test_service")

            # 验证定位器的try_get方法被调�?            mock_locator.try_get.assert_called_once_with(str, "test_service")
