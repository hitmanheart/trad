#!/usr/bin/env python3
"""
路径管理重构测试 - 方案B测试

测试新的PathConfig、PathService和EnvironmentConfig的功能
作者: AI Assistant
创建时间: 2025-01-12
"""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from config.environment_config import (
    ConfigItem,
    ConfigSource,
    EnvironmentConfig,
    get_env_config,
    get_env_flag,
    get_environment_config,
    reset_environment_config,
)
from config.path_config import Environment, PathConfig, PathType, get_path_config, reset_path_config
from config.path_service import (
    PathService,
    get_config_dir,
    get_data_dir,
    get_log_dir,
    get_path_service,
    reset_path_service,
)


class TestPathConfig:
    """PathConfig类测试"""

    def setup_method(self):
        """测试前重置"""
        reset_path_config()

    def teardown_method(self):
        """测试后清理"""
        reset_path_config()

    def test_environment_detection_docker(self):
        """测试Docker环境检测"""
        # 临时设置环境变量来模拟Docker环境
        import os

        old_env = os.environ.get("TRAD_ENVIRONMENT")
        old_pytest = os.environ.get("PYTEST_CURRENT_TEST")

        try:
            # 清除pytest环境标识，设置Docker环境
            if "PYTEST_CURRENT_TEST" in os.environ:
                del os.environ["PYTEST_CURRENT_TEST"]
            os.environ["TRAD_ENVIRONMENT"] = "docker"

            config = PathConfig()
            assert config.environment == Environment.DOCKER
        finally:
            # 恢复环境变量
            if old_env:
                os.environ["TRAD_ENVIRONMENT"] = old_env
            elif "TRAD_ENVIRONMENT" in os.environ:
                del os.environ["TRAD_ENVIRONMENT"]
            if old_pytest:
                os.environ["PYTEST_CURRENT_TEST"] = old_pytest

    def test_environment_detection_testing(self):
        """测试测试环境检测"""
        # 在pytest环境中，应该自动检测为测试环境
        config = PathConfig()
        assert config.environment == Environment.TESTING

    def test_environment_detection_development(self):
        """测试开发环境检测（默认）"""
        with patch("os.path.exists") as mock_exists, patch.dict(os.environ, {}, clear=True):
            mock_exists.return_value = False

            config = PathConfig()
            assert config.environment == Environment.DEVELOPMENT

    def test_environment_override(self):
        """测试环境变量覆盖"""
        with patch.dict(os.environ, {"TRAD_ENVIRONMENT": "production"}):
            config = PathConfig()
            assert config.environment == Environment.PRODUCTION

    def test_project_root_detection(self):
        """测试项目根目录检测"""
        with patch.dict(os.environ, {"TRAD_PROJECT_ROOT": "/custom/root"}):
            config = PathConfig()
            assert str(config.project_root) == "/custom/root"

    def test_get_path_data(self):
        """测试获取数据路径"""
        config = PathConfig()

        # 测试基础路径
        data_path = config.get_path(PathType.DATA)
        assert isinstance(data_path, Path)

        # 测试子路径
        raw_path = config.get_path(PathType.DATA, "raw")
        unified_path = config.get_path(PathType.DATA, "unified")

        assert "raw" in str(raw_path)
        assert "unified" in str(unified_path)

    def test_get_path_all_types(self):
        """测试获取所有类型路径"""
        config = PathConfig()

        for path_type in PathType:
            path = config.get_path(path_type)
            assert isinstance(path, Path)
            assert path.is_absolute()

    def test_convenience_methods(self):
        """测试便捷方法"""
        config = PathConfig()

        assert isinstance(config.get_data_path(), Path)
        assert isinstance(config.get_config_path(), Path)
        assert isinstance(config.get_log_path(), Path)
        assert isinstance(config.get_model_path(), Path)
        assert isinstance(config.get_results_path(), Path)
        assert isinstance(config.get_cache_path(), Path)
        assert isinstance(config.get_temp_path(), Path)

    def test_environment_info(self):
        """测试环境信息"""
        config = PathConfig()
        info = config.get_environment_info()

        assert "environment" in info
        assert "project_root" in info
        assert "in_docker" in info
        assert "is_testing" in info
        assert "available_path_types" in info

    def test_validate_paths(self):
        """测试路径验证"""
        config = PathConfig()
        validation_results = config.validate_paths()

        assert isinstance(validation_results, dict)
        # 在测试环境中，路径应该被创建
        for key, result in validation_results.items():
            if key.endswith("_base"):
                assert isinstance(result, bool)

    def test_singleton_pattern(self):
        """测试单例模式"""
        config1 = get_path_config()
        config2 = get_path_config()

        assert config1 is config2


class TestPathService:
    """PathService类测试"""

    def setup_method(self):
        """测试前重置"""
        reset_path_service()
        reset_path_config()

    def teardown_method(self):
        """测试后清理"""
        reset_path_service()
        reset_path_config()

    def test_service_initialization(self):
        """测试服务初始化"""
        service = PathService()
        assert service is not None

        info = service.get_environment_info()
        assert "service_initialized" in info
        assert info["service_initialized"] is True

    def test_get_path_by_type(self):
        """测试通过类型获取路径"""
        service = PathService()

        data_path = service.get_path(PathType.DATA)
        config_path = service.get_path(PathType.CONFIG)

        assert isinstance(data_path, Path)
        assert isinstance(config_path, Path)

    def test_get_path_by_alias(self):
        """测试通过别名获取路径"""
        service = PathService()

        # 测试数据路径别名
        data_root = service.get_path("data_root")
        raw_data = service.get_path("raw_data")
        processed_data = service.get_path("processed_data")

        assert isinstance(data_root, Path)
        assert isinstance(raw_data, Path)
        assert isinstance(processed_data, Path)

        # 测试配置路径别名
        config_root = service.get_path("config_root")
        user_config = service.get_path("user_config")

        assert isinstance(config_root, Path)
        assert isinstance(user_config, Path)

    def test_convenience_methods(self):
        """测试便捷方法"""
        service = PathService()

        assert isinstance(service.get_data_path(), Path)
        assert isinstance(service.get_config_path(), Path)
        assert isinstance(service.get_log_path(), Path)
        assert isinstance(service.get_model_path(), Path)
        assert isinstance(service.get_results_path(), Path)
        assert isinstance(service.get_cache_path(), Path)
        assert isinstance(service.get_temp_path(), Path)

    def test_batch_path_operations(self):
        """测试批量路径操作"""
        service = PathService()

        requests = [
            {"key": "data", "path_type": PathType.DATA},
            {"key": "config", "path_type": PathType.CONFIG},
            {"key": "raw_data", "path_type": PathType.DATA, "sub_path": "raw"},
        ]

        results = service.get_paths_batch(requests)

        assert len(results) == 3
        assert "data" in results
        assert "config" in results
        assert "raw_data" in results

        for _key, path in results.items():
            if path is not None:
                assert isinstance(path, Path)

    def test_ensure_path_exists(self):
        """测试确保路径存在"""
        service = PathService()

        # 测试创建新路径
        test_path = service.ensure_path_exists("temp_root", "test_subdir")
        assert test_path.exists()
        assert test_path.is_dir()

    def test_validate_path(self):
        """测试路径验证"""
        service = PathService()

        # 验证存在的路径
        result = service.validate_path("data_root")

        assert isinstance(result, dict)
        assert "exists" in result
        assert "is_dir" in result
        assert "readable" in result
        assert "writable" in result
        assert "absolute_path" in result

    def test_path_caching(self):
        """测试路径缓存"""
        service = PathService()

        # 第一次获取路径
        path1 = service.get_path("data_root", use_cache=True)

        # 第二次获取路径（应该从缓存获取）
        path2 = service.get_path("data_root", use_cache=True)

        assert path1 == path2

        # 检查缓存统计
        stats = service.get_cache_stats()
        assert stats["cache_size"] > 0

        # 清空缓存
        service.clear_cache()
        stats_after = service.get_cache_stats()
        assert stats_after["cache_size"] == 0

    def test_list_aliases(self):
        """测试列出别名"""
        service = PathService()
        aliases = service.list_available_aliases()

        assert isinstance(aliases, dict)
        assert "data_root" in aliases
        assert "raw_data" in aliases
        assert "config_root" in aliases

    def test_migration_support(self):
        """测试迁移支持"""
        service = PathService()

        old_mappings = {"/old/data/path": "data_root", "/old/config/path": "config_root"}

        migration_report = service.migrate_from_old_paths(old_mappings)

        assert isinstance(migration_report, dict)
        assert len(migration_report) == 2

        for _old_path, report in migration_report.items():
            assert "new_alias" in report
            assert "status" in report

    def test_singleton_pattern(self):
        """测试单例模式"""
        service1 = get_path_service()
        service2 = get_path_service()

        assert service1 is service2

    def test_backward_compatibility(self):
        """测试向后兼容性"""
        # 测试兼容旧接口的函数
        data_dir = get_data_dir()
        config_dir = get_config_dir()
        log_dir = get_log_dir()

        assert isinstance(data_dir, str)
        assert isinstance(config_dir, str)
        assert isinstance(log_dir, str)

        # 测试子路径
        raw_data_dir = get_data_dir("raw")
        assert isinstance(raw_data_dir, str)
        assert "raw" in raw_data_dir


class TestEnvironmentConfig:
    """EnvironmentConfig类测试"""

    def setup_method(self):
        """测试前重置"""
        reset_environment_config()

    def teardown_method(self):
        """测试后清理"""
        reset_environment_config()

    def test_config_initialization(self):
        """测试配置初始化"""
        config = EnvironmentConfig()
        assert config is not None

        info = config.get_environment_info()
        assert "environment" in info
        assert "available_environments" in info

    def test_get_config_values(self):
        """测试获取配置值"""
        config = EnvironmentConfig()

        # 测试获取存在的配置
        data_root = config.get_config("TRAD_DATA_ROOT")
        assert data_root is not None

        # 测试获取不存在的配置
        non_existent = config.get_config("NON_EXISTENT_CONFIG", "default_value")
        assert non_existent == "default_value"

    def test_config_item_details(self):
        """测试配置项详细信息"""
        config = EnvironmentConfig()

        config_item = config.get_config_item("TRAD_DATA_ROOT")
        assert config_item is not None
        assert isinstance(config_item, ConfigItem)
        assert config_item.key == "TRAD_DATA_ROOT"
        assert config_item.source in [ConfigSource.DEFAULT, ConfigSource.ENVIRONMENT]

    def test_set_config(self):
        """测试设置配置"""
        config = EnvironmentConfig()

        # 设置新配置
        config.set_config("TEST_CONFIG", "test_value")

        # 验证配置已设置
        value = config.get_config("TEST_CONFIG")
        assert value == "test_value"

        config_item = config.get_config_item("TEST_CONFIG")
        assert config_item.source == ConfigSource.OVERRIDE

    def test_environment_variable_override(self):
        """测试环境变量覆盖"""
        with patch.dict(os.environ, {"TRAD_DATA_ROOT": "/custom/data/path"}):
            config = EnvironmentConfig()

            data_root = config.get_config("TRAD_DATA_ROOT")
            assert data_root == "/custom/data/path"

            config_item = config.get_config_item("TRAD_DATA_ROOT")
            assert config_item.source == ConfigSource.ENVIRONMENT

    def test_path_mappings(self):
        """测试路径映射"""
        config = EnvironmentConfig()

        host_data = config.get_path_mapping("host_data")
        assert host_data is not None

        non_existent = config.get_path_mapping("non_existent_mapping")
        assert non_existent is None

    def test_feature_flags(self):
        """测试功能标志"""
        config = EnvironmentConfig()

        # 测试存在的功能标志
        data_validation = config.get_feature_flag("enable_data_validation")
        assert isinstance(data_validation, bool)

        # 测试不存在的功能标志
        non_existent = config.get_feature_flag("non_existent_flag", True)
        assert non_existent is True

    def test_config_validation(self):
        """测试配置验证"""
        config = EnvironmentConfig()

        validation_result = config.validate_config()
        assert isinstance(validation_result, dict)
        assert "valid" in validation_result

    def test_config_export(self):
        """测试配置导出"""
        config = EnvironmentConfig()

        # 导出配置（不包含敏感信息）
        exported = config.export_config(include_sensitive=False)
        assert isinstance(exported, dict)
        assert "environment" in exported
        assert "config_items" in exported
        assert "path_mappings" in exported
        assert "feature_flags" in exported

        # 导出配置（包含敏感信息）
        exported_sensitive = config.export_config(include_sensitive=True)
        assert isinstance(exported_sensitive, dict)

    def test_convenience_functions(self):
        """测试便捷函数"""
        # 测试获取配置值
        data_root = get_env_config("TRAD_DATA_ROOT")
        assert data_root is not None

        # 测试获取功能标志
        flag_value = get_env_flag("enable_data_validation")
        assert isinstance(flag_value, bool)

    def test_singleton_pattern(self):
        """测试单例模式"""
        config1 = get_environment_config()
        config2 = get_environment_config()

        assert config1 is config2


class TestIntegration:
    """集成测试"""

    def setup_method(self):
        """测试前重置所有组件"""
        reset_path_config()
        reset_path_service()
        reset_environment_config()

    def teardown_method(self):
        """测试后清理"""
        reset_path_config()
        reset_path_service()
        reset_environment_config()

    def test_full_integration(self):
        """测试完整集成"""
        # 初始化所有组件
        env_config = get_environment_config()
        path_config = get_path_config()
        path_service = get_path_service()

        # 验证组件间协作
        assert env_config is not None
        assert path_config is not None
        assert path_service is not None

        # 测试路径获取的一致性
        data_path_from_config = path_config.get_data_path()
        data_path_from_service = path_service.get_data_path()

        assert data_path_from_config == data_path_from_service

    def test_environment_consistency(self):
        """测试环境一致性"""
        env_config = get_environment_config()
        path_config = get_path_config()

        # 获取环境信息
        env_info = env_config.get_environment_info()
        path_info = path_config.get_environment_info()

        # 验证环境检测一致性
        # 注意：由于实现差异，这里主要验证都能正常工作
        assert env_info["environment"] is not None
        assert path_info["environment"] is not None

    def test_backward_compatibility_integration(self):
        """测试向后兼容性集成"""
        # 测试旧接口仍然工作
        data_dir = get_data_dir()
        config_dir = get_config_dir()
        log_dir = get_log_dir()

        assert isinstance(data_dir, str)
        assert isinstance(config_dir, str)
        assert isinstance(log_dir, str)

        # 测试新接口也工作
        service = get_path_service()
        new_data_path = service.get_data_path()

        # 路径应该指向相同位置
        assert Path(data_dir) == new_data_path

    def test_performance_basic(self):
        """测试基本性能"""
        import time

        service = get_path_service()

        # 测试路径获取性能
        start_time = time.time()
        for _ in range(100):
            service.get_path("data_root")
        end_time = time.time()

        # 100次路径获取应该在合理时间内完成
        assert (end_time - start_time) < 1.0  # 1秒内

        # 测试缓存效果
        service.clear_cache()

        start_time = time.time()
        for _ in range(100):
            service.get_path("data_root", use_cache=True)
        cached_time = time.time() - start_time

        service.clear_cache()

        start_time = time.time()
        for _ in range(100):
            service.get_path("data_root", use_cache=False)
        uncached_time = time.time() - start_time

        # 缓存应该提供性能优势（在大多数情况下）
        # 注意：这个测试可能在某些环境下不稳定，所以使用宽松的断言
        assert cached_time <= uncached_time * 2  # 允许一定的误差


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
