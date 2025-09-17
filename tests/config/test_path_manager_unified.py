#!/usr/bin/env python3
"""
路径管理器统一配置测试

验证方案A：最小入侵统一路径配置的正确性
"""

from unittest.mock import patch

import pytest

from config.path_manager import PathManager, get_path_manager, reset_path_manager


class TestPathManagerUnified:
    """路径管理器统一配置测试类"""

    def setup_method(self):
        """测试前重置路径管理器"""
        reset_path_manager()

    def teardown_method(self):
        """测试后重置路径管理器"""
        reset_path_manager()

    def test_docker_unified_path(self):
        """测试Docker环境下的统一路径配置"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            path_manager = PathManager()

            # 验证统一数据路径
            data_dir = path_manager.get_data_dir()
            assert str(data_dir) == "/app/data/trad_data/unified"

            # 验证子目录路径
            raw_dir = path_manager.get_data_dir("raw")
            assert str(raw_dir) == "/app/data/trad_data/unified/raw"

            stock_dir = path_manager.get_data_dir("raw/stock/daily")
            assert str(stock_dir) == "/app/data/trad_data/unified/raw/stock/daily"

            fund_dir = path_manager.get_data_dir("raw/fund")
            assert str(fund_dir) == "/app/data/trad_data/unified/raw/fund"

    def test_local_unified_path(self):
        """测试本地环境下的统一路径配置"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=False),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            path_manager = PathManager()
            project_root = path_manager.project_root

            # 验证统一数据路径
            data_dir = path_manager.get_data_dir()
            expected_path = project_root / "data" / "trad_data" / "unified"
            assert data_dir == expected_path

            # 验证子目录路径
            raw_dir = path_manager.get_data_dir("raw")
            expected_raw_path = project_root / "data" / "trad_data" / "unified" / "raw"
            assert raw_dir == expected_raw_path

    def test_testing_environment_path(self):
        """测试测试环境下的路径配置"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=True),
        ):
            path_manager = PathManager()

            # 验证测试环境数据路径
            data_dir = path_manager.get_data_dir()
            assert str(data_dir) == "/app/data/trad_data/unified"

            raw_dir = path_manager.get_data_dir("raw")
            assert str(raw_dir) == "/app/data/trad_data/unified/raw"

    def test_global_path_manager_singleton(self):
        """测试全局路径管理器单例模式"""
        # 重置后获取新实例
        reset_path_manager()
        manager1 = get_path_manager()
        manager2 = get_path_manager()

        # 验证单例模式
        assert manager1 is manager2

        # 验证路径一致性
        path1 = manager1.get_data_dir("raw")
        path2 = manager2.get_data_dir("raw")
        assert path1 == path2

    def test_environment_info_unified(self):
        """测试环境信息包含统一路径"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            path_manager = PathManager()
            env_info = path_manager.get_environment_info()

            # 验证环境信息包含正确的统一路径
            assert env_info["data_dir"] == "/app/data/trad_data/unified"
            assert env_info["in_docker"] is True
            assert env_info["is_testing"] is False

    @patch("pathlib.Path.mkdir")
    def test_directory_creation(self, mock_mkdir):
        """测试目录自动创建功能"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            path_manager = PathManager()
            path_manager.get_data_dir("raw/stock/daily")

            # 验证目录创建被调用
            mock_mkdir.assert_called_with(parents=True, exist_ok=True)

    def test_backward_compatibility(self):
        """测试向后兼容性"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            path_manager = PathManager()

            # 验证原有接口仍然可用
            assert hasattr(path_manager, "get_data_dir")
            assert hasattr(path_manager, "get_config_dir")
            assert hasattr(path_manager, "get_log_dir")
            assert hasattr(path_manager, "get_model_dir")
            assert hasattr(path_manager, "get_results_dir")

            # 验证属性访问
            assert hasattr(path_manager, "project_root")
            assert hasattr(path_manager, "in_docker")
            assert hasattr(path_manager, "is_testing")


class TestServiceIntegration:
    """服务集成测试类"""

    def setup_method(self):
        """测试前重置路径管理器"""
        reset_path_manager()

    def teardown_method(self):
        """测试后重置路径管理器"""
        reset_path_manager()

    def test_gap_analysis_service_path_integration(self):
        """测试GapAnalysisService路径集成"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            from config.path_manager import get_path_manager

            path_manager = get_path_manager()

            # 验证GapAnalysisService使用的路径
            expected_path = path_manager.get_data_dir("raw")
            assert str(expected_path) == "/app/data/trad_data/unified/raw"

    def test_data_service_adapter_path_integration(self):
        """测试DataServiceAdapter路径集成"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            from config.path_manager import get_path_manager

            path_manager = get_path_manager()

            # 验证股票数据路径
            stock_path = path_manager.get_data_dir("raw/stock/daily")
            assert str(stock_path) == "/app/data/trad_data/unified/raw/stock/daily"

            # 验证资金数据路径
            fund_path = path_manager.get_data_dir("raw/fund")
            assert str(fund_path) == "/app/data/trad_data/unified/raw/fund"

    def test_data_service_coordinator_path_integration(self):
        """测试DataServiceCoordinator路径集成"""
        with (
            patch.object(PathManager, "_detect_docker_environment", return_value=True),
            patch.object(PathManager, "_detect_testing_environment", return_value=False),
        ):
            from config.path_manager import get_path_manager

            path_manager = get_path_manager()

            # 验证默认配置路径
            stock_config_path = path_manager.get_data_dir("raw/stock/daily")
            fund_config_path = path_manager.get_data_dir("raw/fund")

            assert str(stock_config_path) == "/app/data/trad_data/unified/raw/stock/daily"
            assert str(fund_config_path) == "/app/data/trad_data/unified/raw/fund"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
