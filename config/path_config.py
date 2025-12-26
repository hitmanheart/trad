#!/usr/bin/env python3
"""路径配置管理模块 - 方案B：彻底重构路径管理

提供环境感知的路径配置管理，支持开发/生产环境自动切换
作者: AI Assistant
创建时间: 2025-01-12
"""

import logging
import os
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir

logger = logging.getLogger(__name__)


class Environment(Enum):
    """环境类型枚举"""

    DEVELOPMENT = "development"  # 开发环境
    TESTING = "testing"  # 测试环境
    PRODUCTION = "production"  # 生产环境
    DOCKER = "docker"  # Docker容器环境


class PathType(Enum):
    """路径类型枚举"""

    DATA = "data"  # 数据目录
    CONFIG = "config"  # 配置目录
    LOG = "log"  # 日志目录
    MODEL = "model"  # 模型目录
    RESULTS = "results"  # 结果目录
    CACHE = "cache"  # 缓存目录
    TEMP = "temp"  # 临时目录


@dataclass
class PathMapping:
    """路径映射配置"""

    base_path: str  # 基础路径
    sub_paths: dict[str, str]  # 子路径映射
    create_if_missing: bool = True  # 如果不存在是否自动创建


class PathConfig:
    """环境感知的路径配置管理器

    特性：
    1. 自动检测运行环境（Docker/本地/测试）
    2. 支持环境变量覆盖默认配置
    3. 提供统一的路径获取接口
    4. 自动创建必要的目录结构
    5. 支持路径映射和别名
    """

    def __init__(self):
        self._environment = self._detect_environment()
        self._project_root = self._detect_project_root()
        self._path_mappings = self._initialize_path_mappings()
        self._logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 初始化路径配置
        self._setup_paths()

        self._logger.info(
            f"路径配置初始化完成: 环境={self._environment.value}, 项目根目录={self._project_root}",
        )

    def _detect_environment(self) -> Environment:
        """自动检测运行环境"""
        # 检查环境变量
        env_var = os.getenv("TRAD_ENVIRONMENT", "").lower()
        if env_var:
            try:
                return Environment(env_var)
            except ValueError:
                pass

        # 优先检查是否在测试环境中（pytest优先级高于Docker检测）
        if "pytest" in os.environ.get("_", "") or os.getenv("PYTEST_CURRENT_TEST"):
            return Environment.TESTING

        # 检查是否在Docker容器中
        if os.path.exists("/.dockerenv") or os.getenv("DOCKER_CONTAINER"):
            return Environment.DOCKER

        # 默认为开发环境
        return Environment.DEVELOPMENT

    def _detect_project_root(self) -> Path:
        """检测项目根目录"""
        # 优先使用环境变量
        root_env = os.getenv("TRAD_PROJECT_ROOT")
        if root_env:
            return Path(root_env)

        # Docker环境下的固定路径
        if self._environment == Environment.DOCKER:
            return Path("/app")

        # 从当前文件位置推断项目根目录
        current_file = Path(__file__).resolve()
        for parent in current_file.parents:
            if (parent / "requirements.txt").exists() or (parent / "pyproject.toml").exists():
                return parent

        # 回退到当前工作目录
        return Path.cwd()

    def _initialize_path_mappings(self) -> dict[Environment, dict[PathType, PathMapping]]:
        """初始化不同环境的路径映射配置"""
        mappings = {}

        # Docker环境路径配置
        mappings[Environment.DOCKER] = {
            PathType.DATA: PathMapping(
                base_path=resolve_data_dir(default=DEFAULT_DATA_DIR),
                sub_paths={
                    "unified": "unified",
                    "raw": "unified/raw",
                    "processed": "unified/processed",
                    "cache": "cache",
                    "backup": "backup",
                },
            ),
            PathType.CONFIG: PathMapping(
                base_path="/app/config",
                sub_paths={"user": "user", "system": "system"},
            ),
            PathType.LOG: PathMapping(
                base_path="/app/logs",
                sub_paths={"app": "app", "system": "system", "audit": "audit"},
            ),
            PathType.MODEL: PathMapping(
                base_path="/app/models",
                sub_paths={"trained": "trained", "cache": "cache"},
            ),
            PathType.RESULTS: PathMapping(
                base_path="/app/results",
                sub_paths={"reports": "reports", "analysis": "analysis"},
            ),
            PathType.CACHE: PathMapping(
                base_path="/app/cache",
                sub_paths={"data": "data", "model": "model"},
            ),
            PathType.TEMP: PathMapping(
                base_path="/app/temp",
                sub_paths={"processing": "processing", "download": "download"},
            ),
        }

        # 开发环境路径配置
        dev_base = str(self._project_root)
        mappings[Environment.DEVELOPMENT] = {
            PathType.DATA: PathMapping(
                base_path=resolve_data_dir(default=f"{dev_base}/trad_data"),
                sub_paths={
                    "unified": "unified",
                    "raw": "unified/raw",
                    "processed": "unified/processed",
                    "cache": "cache",
                    "backup": "backup",
                },
            ),
            PathType.CONFIG: PathMapping(
                base_path=f"{dev_base}/config",
                sub_paths={"user": "user", "system": "system"},
            ),
            PathType.LOG: PathMapping(
                base_path=f"{dev_base}/logs",
                sub_paths={"app": "app", "system": "system", "audit": "audit"},
            ),
            PathType.MODEL: PathMapping(
                base_path=f"{dev_base}/models",
                sub_paths={"trained": "trained", "cache": "cache"},
            ),
            PathType.RESULTS: PathMapping(
                base_path=f"{dev_base}/results",
                sub_paths={"reports": "reports", "analysis": "analysis"},
            ),
            PathType.CACHE: PathMapping(
                base_path=f"{dev_base}/cache",
                sub_paths={"data": "data", "model": "model"},
            ),
            PathType.TEMP: PathMapping(
                base_path=f"{dev_base}/temp",
                sub_paths={"processing": "processing", "download": "download"},
            ),
        }

        # 测试环境使用临时目录
        test_base = tempfile.gettempdir()
        mappings[Environment.TESTING] = {
            PathType.DATA: PathMapping(
                base_path=f"{test_base}/trad_test/data",
                sub_paths={
                    "unified": "unified",
                    "raw": "unified/raw",
                    "processed": "unified/processed",
                    "cache": "cache",
                    "backup": "backup",
                },
            ),
            PathType.CONFIG: PathMapping(
                base_path=f"{test_base}/trad_test/config",
                sub_paths={"user": "user", "system": "system"},
            ),
            PathType.LOG: PathMapping(
                base_path=f"{test_base}/trad_test/logs",
                sub_paths={"app": "app", "system": "system", "audit": "audit"},
            ),
            PathType.MODEL: PathMapping(
                base_path=f"{test_base}/trad_test/models",
                sub_paths={"trained": "trained", "cache": "cache"},
            ),
            PathType.RESULTS: PathMapping(
                base_path=f"{test_base}/trad_test/results",
                sub_paths={"reports": "reports", "analysis": "analysis"},
            ),
            PathType.CACHE: PathMapping(
                base_path=f"{test_base}/trad_test/cache",
                sub_paths={"data": "data", "model": "model"},
            ),
            PathType.TEMP: PathMapping(
                base_path=f"{test_base}/trad_test/temp",
                sub_paths={"processing": "processing", "download": "download"},
            ),
        }

        # 生产环境复用Docker配置
        mappings[Environment.PRODUCTION] = mappings[Environment.DOCKER]

        return mappings

    def _setup_paths(self):
        """设置和创建必要的路径"""
        current_mappings = self._path_mappings.get(self._environment, {})

        for _path_type, mapping in current_mappings.items():
            if mapping.create_if_missing:
                # 创建基础路径
                base_path = Path(mapping.base_path)
                base_path.mkdir(parents=True, exist_ok=True)

                # 创建子路径
                for _sub_name, sub_path in mapping.sub_paths.items():
                    full_path = base_path / sub_path
                    full_path.mkdir(parents=True, exist_ok=True)

    def get_path(self, path_type: PathType, sub_path: str | None = None) -> Path:
        """获取指定类型的路径

        Args:
            path_type: 路径类型
            sub_path: 子路径名称或相对路径

        Returns:
            Path对象

        """
        mapping = self._path_mappings.get(self._environment, {}).get(path_type)
        if not mapping:
            raise ValueError(
                f"未找到环境 {self._environment.value} 的路径类型 {path_type.value} 配置",
            )

        base_path = Path(mapping.base_path)

        if sub_path is None:
            return base_path

        # 检查是否为预定义的子路径
        if sub_path in mapping.sub_paths:
            return base_path / mapping.sub_paths[sub_path]

        # 直接作为相对路径处理
        return base_path / sub_path

    def get_data_path(self, sub_path: str | None = None) -> Path:
        """获取数据路径（便捷方法）"""
        return self.get_path(PathType.DATA, sub_path)

    def get_config_path(self, sub_path: str | None = None) -> Path:
        """获取配置路径（便捷方法）"""
        return self.get_path(PathType.CONFIG, sub_path)

    def get_log_path(self, sub_path: str | None = None) -> Path:
        """获取日志路径（便捷方法）"""
        return self.get_path(PathType.LOG, sub_path)

    def get_model_path(self, sub_path: str | None = None) -> Path:
        """获取模型路径（便捷方法）"""
        return self.get_path(PathType.MODEL, sub_path)

    def get_results_path(self, sub_path: str | None = None) -> Path:
        """获取结果路径（便捷方法）"""
        return self.get_path(PathType.RESULTS, sub_path)

    def get_cache_path(self, sub_path: str | None = None) -> Path:
        """获取缓存路径（便捷方法）"""
        return self.get_path(PathType.CACHE, sub_path)

    def get_temp_path(self, sub_path: str | None = None) -> Path:
        """获取临时路径（便捷方法）"""
        return self.get_path(PathType.TEMP, sub_path)

    @property
    def environment(self) -> Environment:
        """当前环境"""
        return self._environment

    @property
    def project_root(self) -> Path:
        """项目根目录"""
        return self._project_root

    def get_environment_info(self) -> dict[str, str | bool]:
        """获取环境信息"""
        return {
            "environment": self._environment.value,
            "project_root": str(self._project_root),
            "in_docker": self._environment in [Environment.DOCKER, Environment.PRODUCTION],
            "is_testing": self._environment == Environment.TESTING,
            "available_path_types": [pt.value for pt in PathType],
        }

    def validate_paths(self) -> dict[str, bool]:
        """验证所有路径的可访问性"""
        results = {}
        current_mappings = self._path_mappings.get(self._environment, {})

        for path_type, mapping in current_mappings.items():
            base_path = Path(mapping.base_path)
            results[f"{path_type.value}_base"] = base_path.exists() and base_path.is_dir()

            for sub_name, sub_path in mapping.sub_paths.items():
                full_path = base_path / sub_path
                results[f"{path_type.value}_{sub_name}"] = full_path.exists() and full_path.is_dir()

        return results


# 全局路径配置实例
_path_config_instance: PathConfig | None = None


def get_path_config() -> PathConfig:
    """获取全局路径配置实例（单例模式）"""
    global _path_config_instance
    if _path_config_instance is None:
        _path_config_instance = PathConfig()
    return _path_config_instance


def reset_path_config():
    """重置全局路径配置实例（主要用于测试）"""
    global _path_config_instance
    _path_config_instance = None
    logger.info("路径配置已重置")
