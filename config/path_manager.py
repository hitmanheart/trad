"""统一路径管理器

提供跨环境（测试/开发/生产）的路径配置策略，确保路径一致性。
"""

import os
import sys
from pathlib import Path
from typing import TypedDict

from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class PathValidationInfo(TypedDict):
    path: str
    exists: bool
    is_dir: bool | None
    readable: bool | None
    writable: bool | None


class PathValidationResult(TypedDict):
    valid: bool
    errors: list[str]
    warnings: list[str]
    paths_checked: dict[str, PathValidationInfo]


EnvironmentInfo = dict[str, str | bool]


class PathManager:
    """统一路径管理器

    负责管理不同环境下的路径配置，确保测试、开发、生产环境的路径一致性。
    """

    def __init__(self) -> None:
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

        # NOTE: Do NOT treat presence of `unittest`/`pytest` in sys.modules as a
        # testing signal. Some production/UI import graphs may pull in
        # `unittest.mock` (or other stdlib helpers), which would incorrectly
        # route real downloads into test_unified/ and pollute data layout.

        # 检查命令行参数（更精确的检测）
        if any("pytest" in arg for arg in sys.argv):
            return True

        # 检查是否运行测试文件（但排除临时测试脚本）
        if any(
            arg.endswith("_test.py") or arg.endswith("/test_") or "/tests/" in arg
            for arg in sys.argv
        ):
            return True

        # 约定：tools/pytest 下的脚本属于“测试/工具链路”，必须与生产数据隔离
        # 说明：不能只匹配 "/tools/pytest/"，因为实际运行时 sys.argv[0] 常为
        # "tools/pytest/xxx.py"（无前导斜杠）。
        if any("tools/pytest/" in arg.replace("\\", "/") for arg in sys.argv):
            return True

        return False

    def _get_trad_data_root(self) -> Path:
        """获取规范的数据根目录（路径 SSOT：zinfra.config.path_settings）

        说明：
        - 以 resolve_data_dir() 作为唯一事实源，避免多套默认值导致 data/ 复活。
        - 当未显式提供 env 时，默认落到 DEFAULT_DATA_DIR（当前为 /app/trad_data）。
        """
        base = Path(resolve_data_dir(default=DEFAULT_DATA_DIR))
        base.mkdir(parents=True, exist_ok=True)
        return base

    def get_trad_data_root(self) -> Path:
        """获取 trad_data 数据根（不带 unified 子目录）。"""
        return self._get_trad_data_root()

    def get_data_dir(self, subdir: str | None = None) -> Path:
        """获取数据目录路径

        Args:
            subdir: 子目录名称（可选）

        Returns:
            数据目录的Path对象

        """
        # 统一基于 TRAD_DATA_ROOT/{unified|test_unified}
        base_dir = self._get_trad_data_root()
        if self._is_testing:
            data_dir = base_dir / "test_unified"
        else:
            data_dir = base_dir / "unified"

        if subdir:
            normalized = subdir.replace("\\", "/").lstrip("/")
            # 容错：若上游错误传入 unified/* 或 test_unified/*，避免 double-unified
            for prefix in ("unified/", "test_unified/"):
                if normalized == prefix.rstrip("/"):
                    normalized = ""
                    break
                if normalized.startswith(prefix):
                    normalized = normalized[len(prefix) :]
                    break
            if normalized:
                data_dir = data_dir / normalized

        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    def get_temp_dir(self, subdir: str | None = None) -> Path:
        """获取统一临时目录（用于可丢弃缓存/中间产物）。"""
        if self._in_docker:
            base_dir = Path("/app/temp")
        else:
            base_dir = self._project_root / "temp"

        if self._is_testing:
            base_dir = base_dir / "test"

        if subdir:
            base_dir = base_dir / subdir

        base_dir.mkdir(parents=True, exist_ok=True)
        return base_dir

    def get_cache_dir(self, subdir: str | None = None) -> Path:
        """获取缓存目录（与 temp 区分：cache 更偏长期可再生缓存）。"""
        if self._in_docker:
            base_dir = Path("/app/cache")
        else:
            base_dir = self._project_root / "cache"

        if self._is_testing:
            base_dir = base_dir / "test"

        if subdir:
            base_dir = base_dir / subdir

        base_dir.mkdir(parents=True, exist_ok=True)
        return base_dir

    def get_runtime_dir(self, subdir: str | None = None) -> Path:
        """获取运行期目录（runtime_data）。用于写入快照/回放事实/轻量开关配置等。"""
        if self._in_docker:
            base_dir = Path("/app/runtime_data")
        else:
            base_dir = self._project_root / "runtime_data"

        if self._is_testing:
            base_dir = base_dir / "test"

        if subdir:
            base_dir = base_dir / subdir

        base_dir.mkdir(parents=True, exist_ok=True)
        return base_dir

    def get_processed_data_dir(self) -> Path:
        """获取处理后数据目录路径

        Returns:
            处理后数据目录的Path对象

        """
        base_dir = self._get_trad_data_root()
        # A阶段保留测试分支以降低回归风险
        if self._is_testing:
            data_dir = base_dir / "test_unified" / "processed"
        else:
            data_dir = base_dir / "unified" / "processed"

        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    def get_config_dir(self) -> Path:
        """获取配置目录路径"""
        if self._in_docker:
            return Path("/app/config")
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
        if self._is_testing:
            model_dir = self.get_runtime_dir("model_artifacts")
        elif self._in_docker:
            model_dir = Path("/app/models")
        else:
            model_dir = self._project_root / "models"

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

    def get_data_root(self) -> Path:
        """获取数据根目录路径

        Returns:
            数据根目录的Path对象

        """
        return self.get_data_dir()

    def get_data_path(self, sub_path: str | None = None) -> Path:
        """获取数据路径（支持灵活的子路径组合）

        Args:
            sub_path: 子路径，支持多级路径（如 'raw/stock/daily'）

        Returns:
            完整数据路径的Path对象

        """
        return self.get_data_dir(sub_path)

    def get_metadata_dir(self, subdir: str | None = None) -> Path:
        """获取元数据目录路径

        Args:
            subdir: 子目录名称（可选），例如 'storage' 或 'storage/stock_daily'

        Returns:
            元数据目录的Path对象

        """
        base = self._get_trad_data_root() / "metadata"
        if subdir:
            base = base / subdir
        base.mkdir(parents=True, exist_ok=True)
        return base

    def validate_path_config(self) -> PathValidationResult:
        """验证路径配置的有效性

        Returns:
            包含验证结果的字典

        """
        errors: list[str] = []
        warnings: list[str] = []
        paths_checked: dict[str, PathValidationInfo] = {}
        validation_result: PathValidationResult = {
            "valid": True,
            "errors": errors,
            "warnings": warnings,
            "paths_checked": paths_checked,
        }

        # 检查关键路径
        critical_paths = {
            "project_root": self._project_root,
            "data_dir": self.get_data_dir(),
            "config_dir": self.get_config_dir(),
            "log_dir": self.get_log_dir(),
            "model_dir": self.get_model_dir(),
            "results_dir": self.get_results_dir(),
        }

        for path_name, path_obj in critical_paths.items():
            path_info: PathValidationInfo = {
                "path": str(path_obj),
                "exists": path_obj.exists(),
                "is_dir": path_obj.is_dir() if path_obj.exists() else None,
                "readable": os.access(path_obj, os.R_OK) if path_obj.exists() else None,
                "writable": os.access(path_obj, os.W_OK) if path_obj.exists() else None,
            }

            paths_checked[path_name] = path_info

            # 检查路径存在性
            if not path_info["exists"]:
                warnings.append(
                    f"路径不存在: {path_name} -> {path_info['path']}",
                )

            # 检查是否为目录
            elif not path_info["is_dir"]:
                errors.append(
                    f"路径不是目录: {path_name} -> {path_info['path']}",
                )
                validation_result["valid"] = False

            # 检查读写权限
            elif not path_info["readable"]:
                errors.append(
                    f"路径不可读: {path_name} -> {path_info['path']}",
                )
                validation_result["valid"] = False

            elif not path_info["writable"]:
                warnings.append(
                    f"路径不可写: {path_name} -> {path_info['path']}",
                )

        return validation_result

    def diagnose_path_config(self) -> str:
        """诊断路径配置并生成报告

        Returns:
            路径配置诊断报告字符串

        """
        validation = self.validate_path_config()

        report_lines = [
            "=== PathManager 路径配置诊断报告 ===",
            f"整体状态: {'✅ 正常' if validation['valid'] else '❌ 异常'}",
            f"环境信息: Docker={self._in_docker}, Testing={self._is_testing}",
            "",
        ]

        # 路径详情
        report_lines.append("路径详情:")
        for path_name, path_info in validation["paths_checked"].items():
            status = "✅" if path_info["exists"] and path_info["is_dir"] else "❌"
            report_lines.append(f"  {status} {path_name}: {path_info['path']}")
            if path_info["exists"]:
                permissions = []
                if path_info["readable"]:
                    permissions.append("R")
                if path_info["writable"]:
                    permissions.append("W")
                report_lines.append(f"      权限: {'/'.join(permissions) if permissions else '无'}")

        # 错误信息
        if validation["errors"]:
            report_lines.extend(["", "❌ 错误:"])
            for error in validation["errors"]:
                report_lines.append(f"  - {error}")

        # 警告信息
        if validation["warnings"]:
            report_lines.extend(["", "⚠️ 警告:"])
            for warning in validation["warnings"]:
                report_lines.append(f"  - {warning}")

        return "\n".join(report_lines)

    def get_environment_info(self) -> EnvironmentInfo:
        """获取环境信息"""
        return {
            "project_root": str(self._project_root),
            "in_docker": self._in_docker,
            "is_testing": self._is_testing,
            "trad_data_root": str(self.get_trad_data_root()),
            "data_dir": str(self.get_data_dir()),
            "temp_dir": str(self.get_temp_dir()),
            "cache_dir": str(self.get_cache_dir()),
            "runtime_dir": str(self.get_runtime_dir()),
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
        logger.info("路径管理器初始化完成: %s", _path_manager.get_environment_info())
    return _path_manager


def reset_path_manager() -> None:
    """重置路径管理器（主要用于测试）"""
    global _path_manager
    _path_manager = None
    logger.info("路径管理器已重置")
