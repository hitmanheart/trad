#!/usr/bin/env python3
"""
UnifiedDataDownloadService 数据库配置测试模块

测试数据库配置参数的正确传递和使用，确保：
- database_name 参数能正确传递给 BreakpointResumeManager
- 配置驱动的数据库参数读取
- 向后兼容性保证
- 不会回落到默认值的验证
"""

import sys
from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.unified_data_download_service import UnifiedDataDownloadService


class TestUnifiedDataDownloadServiceDatabaseConfig:
    """UnifiedDataDownloadService 数据库配置测试类"""

    @pytest.fixture
    def mock_config_manager(self):
        """模拟配置管理器"""
        config_manager = Mock()

        # 配置get_config_value方法（UnifiedDataDownloadService实际使用的方法）
        def mock_get_config_value(key, default=None):
            config_map = {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
                "data_dir": "/app/data",
                "mongodb": {"uri": "mongodb://mongo:27017"},
            }
            return config_map.get(key, default)

        config_manager.get_config_value = mock_get_config_value
        # 保持向后兼容
        config_manager.get_config.side_effect = (
            lambda key=None, default=None: {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
                "data_dir": "/app/data",
            }
            if key is None
            else {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
                "data_dir": "/app/data",
            }.get(key, default)
        )
        return config_manager

    @pytest.fixture
    def mock_config_manager_with_defaults(self):
        """模拟配置管理器（使用默认值）"""
        config_manager = Mock()
        # 配置get_config_value方法返回默认值
        config_manager.get_config_value = Mock(side_effect=lambda key, default=None: default)
        # 保持向后兼容
        config_manager.get_config.return_value = None
        return config_manager

    def test_database_config_from_config_manager(self, mock_config_manager):
        """测试从配置管理器读取数据库配置"""
        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm = Mock()
            mock_brm_class.return_value = mock_brm

            # 创建服务实例
            UnifiedDataDownloadService(config_manager=mock_config_manager)

            # 验证配置读取（UnifiedDataDownloadService使用get_config_value方法）
            mock_config_manager.get_config_value.assert_any_call("mongodb.db_name", "trading_data")
            mock_config_manager.get_config_value.assert_any_call(
                "mongodb.collection_name", "download_tasks"
            )

            # 验证 BreakpointResumeManager 初始化时传入了正确的参数
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="validation_test_db",
                collection_name="validation_test_collection",
            )

    def test_database_config_with_defaults(self, mock_config_manager_with_defaults):
        """测试使用默认数据库配置"""
        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm_class.return_value = Mock()

            # 创建服务实例
            UnifiedDataDownloadService(config_manager=mock_config_manager_with_defaults)

            # 验证 BreakpointResumeManager 初始化时使用了默认参数
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="trading_data",  # 默认值
                collection_name="download_tasks",  # 默认值
            )

    def test_database_config_parameter_validation(self, mock_config_manager):
        """测试数据库配置参数验证"""
        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm_class.return_value = Mock()

            # 创建服务实例
            UnifiedDataDownloadService(config_manager=mock_config_manager)

            # 验证 BreakpointResumeManager 被正确调用
            assert mock_brm_class.called
            call_args = mock_brm_class.call_args

            # 验证位置参数和关键字参数
            assert len(call_args.args) == 1  # mongo_client作为位置参数
            assert "db_name" in call_args.kwargs
            assert "collection_name" in call_args.kwargs

            # 验证参数值
            assert call_args.kwargs["db_name"] == "validation_test_db"
            assert call_args.kwargs["collection_name"] == "validation_test_collection"

    def test_backward_compatibility(self):
        """测试向后兼容性 - 不传入配置管理器"""
        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm_class.return_value = Mock()

            # 创建服务实例（不传入配置管理器）
            UnifiedDataDownloadService()

            # 验证 BreakpointResumeManager 使用默认参数
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="trading_data",  # 默认值
                collection_name="download_tasks",  # 默认值
            )

    def test_config_logging(self, mock_config_manager, caplog):
        """测试配置日志记录"""
        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm_class.return_value = Mock()

            # 创建服务实例（仅用于验证初始化过程）
            UnifiedDataDownloadService(config_manager=mock_config_manager)

            # 验证日志记录
            assert "初始化BreakpointResumeManager" in caplog.text
            assert "validation_test_db" in caplog.text
            assert "validation_test_collection" in caplog.text

    def test_empty_config_values(self):
        """测试空配置值的处理"""
        config_manager = Mock()

        # 配置get_config_value方法返回空字符串
        def mock_get_config_value(key, default=None):
            config_map = {
                "mongodb.db_name": "",
                "mongodb.collection_name": "",
                "mongodb": {"uri": "mongodb://mongo:27017"},
            }
            return config_map.get(key, default)

        config_manager.get_config_value = mock_get_config_value
        # 保持向后兼容
        config_manager.get_config.side_effect = lambda key, default=None: {
            "mongodb.db_name": "",
            "mongodb.collection_name": "",
        }.get(key, default)

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm_class.return_value = Mock()

            # 创建服务实例（仅用于验证初始化过程）
            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证空值时使用默认值
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="trading_data",  # 应该使用默认值
                collection_name="download_tasks",  # 应该使用默认值
            )

    def test_none_config_values(self):
        """测试None配置值的处理"""
        config_manager = Mock()
        # 配置get_config_value方法返回默认值
        config_manager.get_config_value = Mock(side_effect=lambda key, default=None: default)
        # 保持向后兼容
        config_manager.get_config.return_value = None

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            # 模拟 MongoClient
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client

            # 模拟 BreakpointResumeManager
            mock_brm_class.return_value = Mock()

            # 创建服务实例（仅用于验证初始化过程）
            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证None值时使用默认值
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="trading_data",  # 应该使用默认值
                collection_name="download_tasks",  # 应该使用默认值
            )

    def test_config_manager_get_config_called(self):
        """测试配置管理器的get_config方法被正确调用"""
        config_manager = Mock()

        # 配置get_config_value方法
        def mock_get_config_value(key, default=None):
            config_map = {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
                "mongodb": {"uri": "mongodb://mongo:27017"},
            }
            return config_map.get(key, default)

        config_manager.get_config_value = mock_get_config_value
        # 保持向后兼容
        config_manager.get_config.side_effect = (
            lambda key=None, default=None: {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
            }
            if key is None
            else {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
            }.get(key, default)
        )

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client
            mock_brm_class.return_value = Mock()

            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证BreakpointResumeManager使用了正确的参数
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="validation_test_db",
                collection_name="validation_test_collection",
            )

    def test_backward_compatibility_with_old_config(self):
        """测试向后兼容性：旧配置方式仍然有效"""
        config_manager = Mock()
        # 配置get_config_value方法返回默认值（模拟旧配置）
        config_manager.get_config_value = Mock(side_effect=lambda key, default=None: default)
        # 保持向后兼容
        config_manager.get_config.side_effect = (
            lambda key=None, default=None: {
                "data_dir": "/app/data",
            }
            if key is None
            else {
                "data_dir": "/app/data",
            }.get(key, default)
        )

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client
            mock_brm_class.return_value = Mock()

            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证使用默认值
            mock_brm_class.assert_called_once_with(
                mock_client, db_name="trading_data", collection_name="download_tasks"
            )

    def test_default_values_when_no_config(self):
        """测试没有配置时使用默认值"""
        config_manager = Mock()
        # 配置get_config_value方法返回默认值
        config_manager.get_config_value = Mock(side_effect=lambda key, default=None: default)
        # 保持向后兼容
        config_manager.get_config.side_effect = lambda key=None, default=None: (
            {} if key is None else default
        )

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client
            mock_brm_class.return_value = Mock()

            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证使用默认值
            mock_brm_class.assert_called_once_with(
                mock_client, db_name="trading_data", collection_name="download_tasks"
            )

    def test_partial_config_uses_defaults(self):
        """测试部分配置时，缺失项使用默认值"""
        config_manager = Mock()

        # 配置get_config_value方法，只返回db_name
        def mock_get_config_value(key, default=None):
            config_map = {
                "mongodb.db_name": "partial_db",
                "mongodb": {"uri": "mongodb://mongo:27017"},
            }
            return config_map.get(key, default)

        config_manager.get_config_value = mock_get_config_value
        # 保持向后兼容
        config_manager.get_config.side_effect = (
            lambda key=None, default=None: {
                "mongodb.db_name": "partial_db",
            }
            if key is None
            else {
                "mongodb.db_name": "partial_db",
            }.get(key, default)
        )

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client
            mock_brm_class.return_value = Mock()

            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证部分配置生效，其余使用默认值
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="partial_db",
                collection_name="download_tasks",  # 默认值
            )

    def test_config_validation_with_custom_values(self):
        """测试自定义配置值的验证"""
        config_manager = Mock()

        # 配置get_config_value方法
        def mock_get_config_value(key, default=None):
            config_map = {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
                "mongodb": {"uri": "mongodb://mongo:27017"},
            }
            return config_map.get(key, default)

        config_manager.get_config_value = mock_get_config_value
        # 保持向后兼容
        config_manager.get_config.side_effect = (
            lambda key=None, default=None: {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
            }
            if key is None
            else {
                "mongodb.db_name": "validation_test_db",
                "mongodb.collection_name": "validation_test_collection",
            }.get(key, default)
        )

        with (
            patch("services.unified_data_download_service.MongoClient") as mock_mongo_client,
            patch(
                "services.unified_data_download_service.BreakpointResumeManager"
            ) as mock_brm_class,
        ):
            mock_client = Mock()
            mock_mongo_client.return_value = mock_client
            mock_brm_class.return_value = Mock()

            UnifiedDataDownloadService(config_manager=config_manager)

            # 验证自定义配置值被正确使用
            mock_brm_class.assert_called_once_with(
                mock_client,
                db_name="validation_test_db",
                collection_name="validation_test_collection",
            )


if __name__ == "__main__":
    pytest.main([__file__])
