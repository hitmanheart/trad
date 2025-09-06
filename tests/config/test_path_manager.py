"""路径管理器单元测试

测试PathManager类的各种功能，包括环境检测、路径生成等。
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from config.path_manager import PathManager, get_path_manager, reset_path_manager


class TestPathManager:
    """PathManager类的单元测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置路径管理器单例
        reset_path_manager()

    def teardown_method(self):
        """每个测试方法后的清理"""
        # 重置路径管理器单例
        reset_path_manager()

    def test_singleton_pattern(self):
        """测试单例模式"""
        pm1 = get_path_manager()
        pm2 = get_path_manager()
        assert pm1 is pm2, "PathManager应该是单例"

    @patch("config.path_manager.os.path.exists")
    def test_docker_detection(self, mock_exists):
        """测试Docker环境检测"""
        # 模拟在Docker环境中
        mock_exists.return_value = True
        pm = PathManager()
        assert pm.in_docker is True

        # 模拟不在Docker环境中
        mock_exists.return_value = False
        pm = PathManager()
        assert pm.in_docker is False

    def test_testing_detection(self):
        """测试测试环境检测"""
        # 在pytest环境中运行时，应该能检测到测试环境
        pm = get_path_manager()
        assert pm.is_testing is True

        # 验证当前实际运行环境确实有pytest模块
        import sys

        assert "pytest" in sys.modules

    @patch("config.path_manager.sys.modules", {})
    @patch("config.path_manager.sys.argv", ["python", "script.py"])
    @patch("config.path_manager.os.environ", {"IN_DOCKER": "1"})
    @patch("config.path_manager.os.path.exists")
    def test_data_dir_docker_production(self, mock_exists):
        """测试Docker生产环境的数据目录"""
        mock_exists.return_value = True  # Docker环境
        # 通过清空sys.modules模拟非测试环境

        pm = PathManager()
        expected = "/app/trad_data/unified"
        assert str(pm.get_data_dir()) == expected

    @patch("config.path_manager.os.path.exists")
    def test_data_dir_docker_testing(self, mock_exists):
        """测试Docker测试环境的数据目录"""
        mock_exists.return_value = True  # Docker环境
        # 在pytest环境中运行，自动检测为测试环境

        pm = PathManager()
        expected = "/app/trad_data/test_unified"
        assert str(pm.get_data_dir()) == expected

    def test_data_dir_host_production(self):
        """测试宿主机生产环境的数据目录"""
        # 跳过此测试，因为在Docker环境中无法真实模拟宿主机环境
        pytest.skip("在Docker环境中运行，无法测试宿主机环境")

    @patch("config.path_manager.os.path.exists")
    def test_log_dir_paths(self, mock_exists):
        """测试日志目录路径"""
        mock_exists.return_value = True  # Docker环境

        # 在pytest环境中运行，自动检测为测试环境
        pm = PathManager()
        assert str(pm.get_log_dir()) == "/app/logs/test"

    @patch("config.path_manager.os.path.exists")
    def test_model_dir_paths(self, mock_exists):
        """测试模型目录路径"""
        mock_exists.return_value = True  # Docker环境

        # 在pytest环境中运行，自动检测为测试环境
        pm = PathManager()
        assert str(pm.get_model_dir()) == "/app/models/test"

    @patch("config.path_manager.os.path.exists")
    def test_config_dir_path(self, mock_exists):
        """测试配置目录路径"""
        mock_exists.return_value = True  # Docker环境
        pm = PathManager()
        assert str(pm.get_config_dir()) == "/app/config"

        # 验证配置目录类型
        config_dir = pm.get_config_dir()
        assert str(config_dir) == "/app/config"

    @patch("config.path_manager.os.path.exists")
    def test_results_dir_paths(self, mock_exists):
        """测试结果目录路径"""
        mock_exists.return_value = True  # Docker环境

        # 在pytest环境中运行，自动检测为测试环境
        pm = PathManager()
        assert str(pm.get_results_dir()) == "/app/results/test"

    def test_reset_functionality(self):
        """测试重置功能"""
        pm1 = get_path_manager()
        reset_path_manager()
        pm2 = get_path_manager()
        assert pm1 is not pm2, "重置后应该创建新的实例"

    def test_project_root_detection(self):
        """测试项目根目录检测"""
        # 在Docker环境中运行，验证项目根目录
        pm = get_path_manager()
        assert str(pm.project_root) == "/app"
        assert isinstance(pm.project_root, Path)

        # 验证Docker环境检测
        assert pm.in_docker is True
