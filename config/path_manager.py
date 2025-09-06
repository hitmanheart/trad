"""统一路径管理器

提供跨环境（测试/开发/生产）的路径配置策略，确保路径一致性。
"""

import os
import sys

from pathlib import Path
from typing import Dict, Optional

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class PathManager:
    """统一路径管理器

    负责管理不同环境下的路径配置，确保测试、开发、生产环境的路径一致性。
    """

    def __init__(self):
        self._project_root = self._detect_project_root()
        self._in_docker = self._detect_docker_environment()
        self._is_testing = self._detect_testing_environment()

    def _detect_project_root(self) -> Path:
        """检测项目根目录"""
        # 从当前文件向上查找包含特定标识文件的目录
        current = Path(__file__).parent
        markers = ["requirements.txt", "docker-compose.yml", ".git"]

        while current != current.parent:
            if any((current / marker).exists() for marker in markers):
                return current
            current = current.parent

        # 如果找不到，使用当前文件的上级目录作为项目根
        return Path(__file__).parent.parent

    def _detect_docker_environment(self) -> bool:
        """检测是否在Docker容器内运行"""
        return os.path.exists("/.dockerenv") or os.getenv("IN_DOCKER") == "1"

    def _detect_testing_environment(self) -> bool:
        """检测是否在测试环境中运行"""
        # 检查环境变量中的测试标识
        if os.environ.get("TESTING") == "true":
            return True

        # 检查pytest相关的环境变量
        if "PYTEST_CURRENT_TEST" in os.environ:
            return True

        # 检查sys.modules中是否有pytest或unittest
        if "pytest" in sys.modules or "unittest" in sys.modules:
            return True

        # 检查命令行参数
        if any("pytest" in arg or "test" in arg for arg in sys.argv):
            return True

        return False

    def get_data_dir(self, subdir: Optional[str] = None) -> Path:
        """获取数据目录路径

        Args:
            subdir: 子目录名称（可选）

        Returns:
            数据目录的Path对象
        """
        if self._in_docker:
            base_dir = Path("/app/trad_data")
        else:
            base_dir = self._project_root / "trad_data"

        # 根据环境选择不同的子目录
        if self._is_testing:
            data_dir = base_dir / "test_unified"
        else:
            data_dir = base_dir / "unified"

        if subdir:
            data_dir = data_dir / subdir

        # 确保目录存在
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    def get_config_dir(self) -> Path:
        """获取配置目录路径"""
        if self._in_docker:
            return Path("/app/config")
        else:
            return self._project_root / "config"

    def get_log_dir(self) -> Path:
        """获取日志目录路径"""
        if self._in_docker:
            base_dir = Path("/app/logs")
        else:
            base_dir = self._project_root / "logs"

        if self._is_testing:
            log_dir = base_dir / "test"
        else:
            log_dir = base_dir

        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir

    def get_model_dir(self) -> Path:
        """获取模型目录路径"""
        if self._in_docker:
            base_dir = Path("/app/models")
        else:
            base_dir = self._project_root / "models"

        if self._is_testing:
            model_dir = base_dir / "test"
        else:
            model_dir = base_dir

        model_dir.mkdir(parents=True, exist_ok=True)
        return model_dir

    def get_results_dir(self) -> Path:
        """获取结果输出目录路径"""
        if self._in_docker:
            base_dir = Path("/app/results")
        else:
            base_dir = self._project_root / "results"

        if self._is_testing:
            results_dir = base_dir / "test"
        else:
            results_dir = base_dir

        results_dir.mkdir(parents=True, exist_ok=True)
        return results_dir

    def get_environment_info(self) -> Dict[str, any]:
        """获取环境信息"""
        return {
            "project_root": str(self._project_root),
            "in_docker": self._in_docker,
            "is_testing": self._is_testing,
            "data_dir": str(self.get_data_dir()),
            "config_dir": str(self.get_config_dir()),
            "log_dir": str(self.get_log_dir()),
            "model_dir": str(self.get_model_dir()),
            "results_dir": str(self.get_results_dir()),
        }

    @property
    def project_root(self) -> Path:
        """项目根目录"""
        return self._project_root

    @property
    def in_docker(self) -> bool:
        """是否在Docker容器内"""
        return self._in_docker

    @property
    def is_testing(self) -> bool:
        """是否在测试环境"""
        return self._is_testing


# 全局路径管理器实例
_path_manager = None


def get_path_manager() -> PathManager:
    """获取全局路径管理器实例"""
    global _path_manager
    if _path_manager is None:
        _path_manager = PathManager()
        logger.info(f"路径管理器初始化完成: {_path_manager.get_environment_info()}")
    return _path_manager


def reset_path_manager():
    """重置路径管理器（主要用于测试）"""
    global _path_manager
    _path_manager = None
    logger.info("路径管理器已重置")
