"""ServiceFactory 单元测试

测试服务工厂的核心功能：
- 统一数据下载器创建
- Gap分析服务创建
- 数据目录服务获取
- 依赖注入集成
- 错误处理
"""

import os
import sys
import unittest
from unittest.mock import Mock, patch

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../../")))

from core.di.service_container import get_container
from core.di.service_factory import ServiceFactory, get_factory


class TestServiceFactory(unittest.TestCase):
    """ServiceFactory 测试类"""

    def setUp(self):
        """测试前准备"""
        self.factory = ServiceFactory()
        # 清理容器状态
        get_container().clear()
        # 重新注册必要的服务
        from core.di.service_container import register_data_catalog_services

        register_data_catalog_services()

    def tearDown(self):
        """测试后清理"""
        get_container().clear()

    @patch("core.di.service_factory.UnifiedDataDownloader")
    @patch("core.di.service_factory.get_container")
    def test_create_unified_data_downloader_with_injected_service(
        self, mock_get_container, mock_downloader_class
    ):
        """测试使用注入服务创建统一数据下载器"""
        # 模拟容器和服务
        mock_container = Mock()
        mock_catalog_service = Mock()
        mock_downloader = Mock()

        mock_get_container.return_value = mock_container
        mock_container.has.return_value = True
        mock_container.get.return_value = mock_catalog_service
        mock_downloader_class.return_value = mock_downloader

        # 调用工厂方法
        result = self.factory.create_unified_data_downloader()

        # 验证调用
        mock_container.has.assert_called_once()
        mock_container.get.assert_called_once()
        mock_downloader_class.assert_called_once_with(catalog_service=mock_catalog_service)
        self.assertEqual(result, mock_downloader)

    @patch("core.di.service_factory.UnifiedDataDownloader")
    @patch("core.di.service_factory.get_container")
    def test_create_unified_data_downloader_without_injected_service(
        self, mock_get_container, mock_downloader_class
    ):
        """测试不使用注入服务创建统一数据下载器"""
        # 模拟容器无服务
        mock_container = Mock()
        mock_downloader = Mock()

        mock_get_container.return_value = mock_container
        mock_container.has.return_value = False
        mock_downloader_class.return_value = mock_downloader

        # 调用工厂方法
        result = self.factory.create_unified_data_downloader()

        # 验证调用
        mock_container.has.assert_called_once()
        mock_container.get.assert_not_called()
        mock_downloader_class.assert_called_once_with()
        self.assertEqual(result, mock_downloader)

    @patch("core.di.service_factory.GapAnalysisService")
    @patch("core.di.service_factory.get_container")
    def test_create_gap_analysis_service_with_injected_service(
        self, mock_get_container, mock_gap_service_class
    ):
        """测试使用注入服务创建Gap分析服务"""
        # 模拟容器和服务
        mock_container = Mock()
        mock_catalog_service = Mock()
        mock_gap_service = Mock()

        mock_get_container.return_value = mock_container
        mock_container.has.return_value = True
        mock_container.get.return_value = mock_catalog_service
        mock_gap_service_class.return_value = mock_gap_service

        # 调用工厂方法
        result = self.factory.create_gap_analysis_service()

        # 验证调用
        mock_container.has.assert_called_once()
        mock_container.get.assert_called_once()
        mock_gap_service_class.assert_called_once_with(catalog_service=mock_catalog_service)
        self.assertEqual(result, mock_gap_service)

    @patch("core.di.service_factory.GapAnalysisService")
    @patch("core.di.service_factory.get_container")
    def test_create_gap_analysis_service_without_injected_service(
        self, mock_get_container, mock_gap_service_class
    ):
        """测试不使用注入服务创建Gap分析服务"""
        # 模拟容器无服务
        mock_container = Mock()
        mock_gap_service = Mock()

        mock_get_container.return_value = mock_container
        mock_container.has.return_value = False
        mock_gap_service_class.return_value = mock_gap_service

        # 调用工厂方法
        result = self.factory.create_gap_analysis_service()

        # 验证调用
        mock_container.has.assert_called_once()
        mock_container.get.assert_not_called()
        mock_gap_service_class.assert_called_once_with()
        self.assertEqual(result, mock_gap_service)

    @patch("core.di.service_factory.get_container")
    def test_get_data_catalog_service_success(self, mock_get_container):
        """测试成功获取数据目录服务"""
        # 模拟容器和服务
        mock_container = Mock()
        mock_catalog_service = Mock()

        mock_get_container.return_value = mock_container
        mock_container.has.return_value = True
        mock_container.get.return_value = mock_catalog_service

        # 调用工厂方法
        result = self.factory.get_data_catalog_service()

        # 验证结果
        self.assertEqual(result, mock_catalog_service)

    @patch("core.di.service_factory.get_container")
    def test_get_data_catalog_service_not_found(self, mock_get_container):
        """测试数据目录服务未找到"""
        # 模拟容器无服务
        mock_container = Mock()

        mock_get_container.return_value = mock_container
        mock_container.has.return_value = False

        # 调用工厂方法
        result = self.factory.get_data_catalog_service()

        # 验证结果
        self.assertIsNone(result)

    @patch("core.di.service_factory.UnifiedDataDownloader")
    @patch("core.di.service_factory.get_container")
    def test_create_unified_data_downloader_exception_handling(
        self, mock_get_container, mock_downloader_class
    ):
        """测试创建统一数据下载器的异常处理"""
        # 模拟容器抛出异常
        mock_container = Mock()
        mock_get_container.return_value = mock_container
        mock_container.has.side_effect = Exception("Container error")

        # 模拟默认创建
        mock_downloader = Mock()
        mock_downloader_class.return_value = mock_downloader

        # 调用工厂方法
        result = self.factory.create_unified_data_downloader()

        # 验证fallback到默认创建
        mock_downloader_class.assert_called_once_with()
        self.assertEqual(result, mock_downloader)

    @patch("core.di.service_factory.GapAnalysisService")
    @patch("core.di.service_factory.get_container")
    def test_create_gap_analysis_service_exception_handling(
        self, mock_get_container, mock_gap_service_class
    ):
        """测试创建Gap分析服务的异常处理"""
        # 模拟容器抛出异常
        mock_container = Mock()
        mock_get_container.return_value = mock_container
        mock_container.get.side_effect = Exception("Service error")
        mock_container.has.return_value = True

        # 模拟默认创建
        mock_gap_service = Mock()
        mock_gap_service_class.return_value = mock_gap_service

        # 调用工厂方法
        result = self.factory.create_gap_analysis_service()

        # 验证fallback到默认创建
        mock_gap_service_class.assert_called_once_with()
        self.assertEqual(result, mock_gap_service)

    def test_global_factory_instance(self):
        """测试全局工厂实例"""
        factory1 = get_factory()
        factory2 = get_factory()

        # 验证单例行为
        self.assertIs(factory1, factory2)
        self.assertIsInstance(factory1, ServiceFactory)

    @patch("core.di.service_factory.create_unified_data_downloader")
    def test_convenience_function_create_unified_data_downloader(self, mock_create_func):
        """测试便捷函数 - 创建统一数据下载器"""
        from core.di.service_factory import create_unified_data_downloader

        mock_downloader = Mock()
        mock_create_func.return_value = mock_downloader

        # 调用便捷函数
        result = create_unified_data_downloader()

        # 验证调用
        mock_create_func.assert_called_once()
        self.assertEqual(result, mock_downloader)

    @patch("core.di.service_factory.create_gap_analysis_service")
    def test_convenience_function_create_gap_analysis_service(self, mock_create_func):
        """测试便捷函数 - 创建Gap分析服务"""
        from core.di.service_factory import create_gap_analysis_service

        mock_service = Mock()
        mock_create_func.return_value = mock_service

        # 调用便捷函数
        result = create_gap_analysis_service()

        # 验证调用
        mock_create_func.assert_called_once()
        self.assertEqual(result, mock_service)

    @patch("core.di.service_factory.get_data_catalog_service")
    def test_convenience_function_get_data_catalog_service(self, mock_get_func):
        """测试便捷函数 - 获取数据目录服务"""
        from core.di.service_factory import get_data_catalog_service

        mock_service = Mock()
        mock_get_func.return_value = mock_service

        # 调用便捷函数
        result = get_data_catalog_service()

        # 验证调用
        mock_get_func.assert_called_once()
        self.assertEqual(result, mock_service)


if __name__ == "__main__":
    unittest.main()
