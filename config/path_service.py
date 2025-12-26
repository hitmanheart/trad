#!/usr/bin/env python3
"""路径服务模块 - 集中化路径管理

提供统一的路径获取接口，替换分散的路径配置
作者: AI Assistant
创建时间: 2025-01-12
"""

import logging
from pathlib import Path
from threading import Lock

from .path_config import PathType
from .path_manager import get_path_manager

logger = logging.getLogger(__name__)


class PathService:
    """集中化路径服务

    特性：
    1. 统一的路径获取接口
    2. 路径缓存和优化
    3. 路径别名支持
    4. 批量路径操作
    5. 路径监控和验证
    """

    def __init__(self):
        self._path_manager = get_path_manager()
        self._logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self._path_cache: dict[str, Path] = {}
        self._cache_lock = Lock()

        # 路径别名映射
        self._aliases = {
            # 数据路径别名
            "data_root": (PathType.DATA, None),
            "raw_data": (PathType.DATA, "unified/raw"),
            "processed_data": (PathType.DATA, "unified/processed"),
            "unified_data": (PathType.DATA, "unified"),
            "data_cache": (PathType.DATA, "cache"),
            "data_backup": (PathType.DATA, "backup"),
            # 配置路径别名
            "config_root": (PathType.CONFIG, None),
            "user_config": (PathType.CONFIG, "user"),
            "system_config": (PathType.CONFIG, "system"),
            # 日志路径别名
            "log_root": (PathType.LOG, None),
            "app_logs": (PathType.LOG, "app"),
            "system_logs": (PathType.LOG, "system"),
            "audit_logs": (PathType.LOG, "audit"),
            # 模型路径别名
            "model_root": (PathType.MODEL, None),
            "trained_models": (PathType.MODEL, "trained"),
            "model_cache": (PathType.MODEL, "cache"),
            # 结果路径别名
            "results_root": (PathType.RESULTS, None),
            "reports": (PathType.RESULTS, "reports"),
            "analysis": (PathType.RESULTS, "analysis"),
            # 缓存路径别名
            "cache_root": (PathType.CACHE, None),
            "cache_data": (PathType.CACHE, "data"),
            "cache_model": (PathType.CACHE, "model"),
            # 临时路径别名
            "temp_root": (PathType.TEMP, None),
            "temp_processing": (PathType.TEMP, "processing"),
            "temp_download": (PathType.TEMP, "download"),
        }

        env = "docker" if self._path_manager.in_docker else "local"
        if self._path_manager.is_testing:
            env = f"{env}-testing"
        self._logger.info(f"路径服务初始化完成，环境: {env}")

    def get_path(
        self,
        path_identifier: str | PathType,
        sub_path: str | None = None,
        use_cache: bool = True,
    ) -> Path:
        """获取路径

        Args:
            path_identifier: 路径标识符（PathType枚举或别名字符串）
            sub_path: 子路径
            use_cache: 是否使用缓存

        Returns:
            Path对象

        """
        # 生成缓存键
        cache_key = f"{path_identifier}:{sub_path or ''}" if use_cache else None

        # 检查缓存
        if cache_key and use_cache:
            with self._cache_lock:
                if cache_key in self._path_cache:
                    return self._path_cache[cache_key]

        # 解析路径标识符
        if isinstance(path_identifier, str):
            if path_identifier in self._aliases:
                path_type, default_sub_path = self._aliases[path_identifier]
                # 如果没有指定sub_path，使用别名的默认sub_path
                if sub_path is None:
                    sub_path = default_sub_path
            else:
                raise ValueError(f"未知的路径别名: {path_identifier}")
        else:
            path_type = path_identifier

        # 获取路径（统一委托 PathManager，确保“单头决策”）
        path = self._resolve_path(path_type, sub_path)

        # 缓存路径
        if cache_key and use_cache:
            with self._cache_lock:
                self._path_cache[cache_key] = path

        return path

    def get_data_path(self, sub_path: str | None = None) -> Path:
        """获取数据路径"""
        return self.get_path(PathType.DATA, sub_path)

    def get_config_path(self, sub_path: str | None = None) -> Path:
        """获取配置路径"""
        return self.get_path(PathType.CONFIG, sub_path)

    def get_log_path(self, sub_path: str | None = None) -> Path:
        """获取日志路径"""
        return self.get_path(PathType.LOG, sub_path)

    def get_model_path(self, sub_path: str | None = None) -> Path:
        """获取模型路径"""
        return self.get_path(PathType.MODEL, sub_path)

    def get_results_path(self, sub_path: str | None = None) -> Path:
        """获取结果路径"""
        return self.get_path(PathType.RESULTS, sub_path)

    def get_cache_path(self, sub_path: str | None = None) -> Path:
        """获取缓存路径"""
        return self.get_path(PathType.CACHE, sub_path)

    def get_temp_path(self, sub_path: str | None = None) -> Path:
        """获取临时路径"""
        return self.get_path(PathType.TEMP, sub_path)

    def _resolve_path(self, path_type: PathType, sub_path: str | None) -> Path:
        if path_type == PathType.DATA:
            base = self._path_manager.get_trad_data_root()
        elif path_type == PathType.CONFIG:
            base = self._path_manager.get_config_dir()
        elif path_type == PathType.LOG:
            base = self._path_manager.get_log_dir()
        elif path_type == PathType.MODEL:
            base = self._path_manager.get_model_dir()
        elif path_type == PathType.RESULTS:
            base = self._path_manager.get_results_dir()
        elif path_type == PathType.CACHE:
            base = self._path_manager.get_cache_dir()
        elif path_type == PathType.TEMP:
            base = self._path_manager.get_temp_dir()
        else:
            raise ValueError(f"未知的路径类型: {path_type}")

        return (base / sub_path) if sub_path else base

    def get_paths_batch(self, path_requests: list[dict[str, str | PathType]]) -> dict[str, Path]:
        """批量获取路径

        Args:
            path_requests: 路径请求列表，每个请求包含 'key', 'path_type', 'sub_path'

        Returns:
            路径字典，键为请求中的key

        """
        results = {}
        for request in path_requests:
            key = request["key"]
            path_type = request["path_type"]
            sub_path = request.get("sub_path")

            try:
                results[key] = self.get_path(path_type, sub_path)
            except Exception as e:
                self._logger.error(f"获取路径失败: {key}, {path_type}, {sub_path}, 错误: {e}")
                results[key] = None

        return results

    def ensure_path_exists(
        self,
        path_identifier: str | PathType,
        sub_path: str | None = None,
    ) -> Path:
        """确保路径存在，如果不存在则创建

        Args:
            path_identifier: 路径标识符
            sub_path: 子路径

        Returns:
            Path对象

        """
        path = self.get_path(path_identifier, sub_path)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_relative_path(
        self,
        path_identifier: str | PathType,
        sub_path: str | None = None,
        relative_to: str | PathType | None = None,
    ) -> Path:
        """获取相对路径

        Args:
            path_identifier: 目标路径标识符
            sub_path: 目标子路径
            relative_to: 相对于哪个路径（默认为项目根目录）

        Returns:
            相对路径

        """
        target_path = self.get_path(path_identifier, sub_path)

        if relative_to is None:
            base_path = self._config.project_root
        else:
            base_path = self.get_path(relative_to)

        try:
            return target_path.relative_to(base_path)
        except ValueError:
            # 如果无法计算相对路径，返回绝对路径
            return target_path

    def validate_path(
        self,
        path_identifier: str | PathType,
        sub_path: str | None = None,
    ) -> dict[str, bool | str]:
        """验证路径

        Args:
            path_identifier: 路径标识符
            sub_path: 子路径

        Returns:
            验证结果字典

        """
        try:
            path = self.get_path(path_identifier, sub_path)

            return {
                "exists": path.exists(),
                "is_dir": path.is_dir() if path.exists() else False,
                "is_file": path.is_file() if path.exists() else False,
                "readable": os.access(path, os.R_OK) if path.exists() else False,
                "writable": os.access(path, os.W_OK) if path.exists() else False,
                "absolute_path": str(path.absolute()),
                "error": None,
            }
        except Exception as e:
            return {
                "exists": False,
                "is_dir": False,
                "is_file": False,
                "readable": False,
                "writable": False,
                "absolute_path": None,
                "error": str(e),
            }

    def list_available_aliases(self) -> dict[str, tuple]:
        """列出所有可用的路径别名"""
        return self._aliases.copy()

    def clear_cache(self):
        """清空路径缓存"""
        with self._cache_lock:
            self._path_cache.clear()
        self._logger.info("路径缓存已清空")

    def get_cache_stats(self) -> dict[str, int]:
        """获取缓存统计信息"""
        with self._cache_lock:
            return {"cache_size": len(self._path_cache), "aliases_count": len(self._aliases)}

    def get_environment_info(self) -> dict[str, str | bool | list[str]]:
        """获取环境信息"""
        info = {
            **self._path_manager.get_environment_info(),
        }
        info.update(
            {
                "available_aliases": list(self._aliases.keys()),
                "cache_enabled": True,
                "service_initialized": True,
            },
        )
        return info

    def migrate_from_old_paths(self, old_path_mappings: dict[str, str]) -> dict[str, str]:
        """从旧路径配置迁移到新路径配置

        Args:
            old_path_mappings: 旧路径映射 {old_path: new_alias}

        Returns:
            迁移结果报告

        """
        migration_report = {}

        for old_path, new_alias in old_path_mappings.items():
            try:
                new_path = self.get_path(new_alias)
                migration_report[old_path] = {
                    "new_alias": new_alias,
                    "new_path": str(new_path),
                    "status": "success",
                }
            except Exception as e:
                migration_report[old_path] = {
                    "new_alias": new_alias,
                    "new_path": None,
                    "status": "failed",
                    "error": str(e),
                }

        return migration_report


# 全局路径服务实例
_path_service_instance: PathService | None = None
_service_lock = Lock()


def get_path_service() -> PathService:
    """获取全局路径服务实例（单例模式）"""
    global _path_service_instance
    if _path_service_instance is None:
        with _service_lock:
            if _path_service_instance is None:
                _path_service_instance = PathService()
    return _path_service_instance


def reset_path_service():
    """重置全局路径服务实例（主要用于测试）"""
    global _path_service_instance
    with _service_lock:
        _path_service_instance = None
    logger.info("路径服务已重置")


# 便捷函数
def get_data_dir(sub_path: str | None = None) -> str:
    """获取数据目录（兼容旧接口）"""
    return str(get_path_service().get_data_path(sub_path))


def get_config_dir(sub_path: str | None = None) -> str:
    """获取配置目录（兼容旧接口）"""
    return str(get_path_service().get_config_path(sub_path))


def get_log_dir(sub_path: str | None = None) -> str:
    """获取日志目录（兼容旧接口）"""
    return str(get_path_service().get_log_path(sub_path))


def get_model_dir(sub_path: str | None = None) -> str:
    """获取模型目录（兼容旧接口）"""
    return str(get_path_service().get_model_path(sub_path))


def get_results_dir(sub_path: str | None = None) -> str:
    """获取结果目录（兼容旧接口）"""
    return str(get_path_service().get_results_path(sub_path))


def get_runtime_dir(sub_path: str | None = None) -> str:
    """获取运行时目录（runtime_data）。

    用于写入“最新快照/可回放事实/轻量开关配置”等运行期文件。
    """
    project_root = Path(__file__).resolve().parents[1]
    runtime_root = project_root / "runtime_data"
    return str(runtime_root / sub_path) if sub_path else str(runtime_root)
