"""回滚管理器

专门处理迁移失败时的回滚策略和数据恢复机制。

主要功能：
1. 创建和管理备份
2. 回滚策略制定
3. 数据恢复机制
4. 配置开关管理
5. 监控告警集成
"""

import hashlib
import json
import shutil
import tempfile
import threading
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

from zinfra.logging import get_logger

logger = get_logger(__name__)
_RECOVERABLE_ROLLBACK_IO_EXCEPTIONS = (
    AttributeError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    zipfile.BadZipFile,
)


class BackupType(Enum):
    """备份类型"""

    FULL = "full"  # 完整备份
    INCREMENTAL = "incremental"  # 增量备份
    DIFFERENTIAL = "differential"  # 差异备份
    SNAPSHOT = "snapshot"  # 快照备份


class RollbackStrategy(Enum):
    """回滚策略"""

    IMMEDIATE = "immediate"  # 立即回滚
    GRACEFUL = "graceful"  # 优雅回滚
    MANUAL = "manual"  # 手动回滚
    CONDITIONAL = "conditional"  # 条件回滚


class RollbackStatus(Enum):
    """回滚状态"""

    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


@dataclass
class BackupInfo:
    """备份信息"""

    backup_id: str
    backup_type: BackupType
    backup_path: str
    created_at: datetime
    size_bytes: int
    file_count: int
    checksum: str
    metadata: dict[str, Any] = None
    is_valid: bool = True


@dataclass
class RollbackPoint:
    """回滚点"""

    point_id: str
    created_at: datetime
    description: str
    backup_info: BackupInfo
    config_snapshot: dict[str, Any]
    migration_state: dict[str, Any]
    dependencies: list[str] = None


@dataclass
class RollbackConfig:
    """回滚配置"""

    strategy: RollbackStrategy = RollbackStrategy.GRACEFUL
    max_backup_count: int = 10
    backup_retention_days: int = 30
    auto_cleanup: bool = True
    verify_backup: bool = True
    parallel_restore: bool = False
    restore_timeout: int = 300  # 秒
    enable_monitoring: bool = True
    alert_on_failure: bool = True
    dry_run_first: bool = True


@dataclass
class RollbackResult:
    """回滚结果"""

    success: bool
    rollback_point_id: str
    start_time: datetime
    end_time: datetime | None = None
    restored_files: list[str] = None
    failed_files: list[str] = None
    error_message: str | None = None
    verification_result: dict[str, Any] | None = None


class RollbackManager:
    """回滚管理器"""

    def __init__(self, project_root: str, config: RollbackConfig = None) -> None:
        self.project_root = Path(project_root)
        self.config = config or RollbackConfig()

        # 备份和回滚目录
        self.backup_root = self.project_root / "backups" / "rollback"
        self.metadata_dir = self.backup_root / "metadata"
        self.config_dir = self.backup_root / "config"

        # 确保目录存在
        self.backup_root.mkdir(parents=True, exist_ok=True)
        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        self.config_dir.mkdir(parents=True, exist_ok=True)

        # 回滚点存储
        self.rollback_points: dict[str, RollbackPoint] = {}
        self.current_rollback_point: str | None = None

        # 状态管理
        self.rollback_status = RollbackStatus.READY
        self.rollback_lock = threading.Lock()

        # 加载现有回滚点
        self._load_rollback_points()

    def create_rollback_point(
        self,
        description: str,
        backup_type: BackupType = BackupType.FULL,
        include_config: bool = True,
        migration_state: dict[str, Any] = None,
    ) -> str:
        """创建回滚点"""
        logger.info("创建回滚点: %s", description)

        point_id = self._generate_point_id()

        try:
            # 创建备份
            backup_info = self._create_backup(point_id, backup_type)

            # 保存配置快照
            config_snapshot = {}
            if include_config:
                config_snapshot = self._capture_config_snapshot()

            # 创建回滚点
            rollback_point = RollbackPoint(
                point_id=point_id,
                created_at=datetime.now(),
                description=description,
                backup_info=backup_info,
                config_snapshot=config_snapshot,
                migration_state=migration_state or {},
                dependencies=self._get_current_dependencies(),
            )

            # 保存回滚点
            self.rollback_points[point_id] = rollback_point
            self._save_rollback_point(rollback_point)

            # 设置为当前回滚点
            self.current_rollback_point = point_id

            # 清理旧的回滚点
            if self.config.auto_cleanup:
                self._cleanup_old_rollback_points()

            logger.info("回滚点创建成功: %s", point_id)
            return point_id

        except Exception as e:
            logger.error("创建回滚点失败: %s", e)
            raise

    def rollback_to_point(
        self, point_id: str, verify_before: bool = True, dry_run: bool = None
    ) -> RollbackResult:
        """回滚到指定点"""
        if dry_run is None:
            dry_run = self.config.dry_run_first

        logger.info("开始回滚到点: %s (dry_run=%s)", point_id, dry_run)

        with self.rollback_lock:
            if self.rollback_status != RollbackStatus.READY:
                raise RuntimeError(f"回滚管理器状态不正确: {self.rollback_status}")

            self.rollback_status = RollbackStatus.IN_PROGRESS

        result = RollbackResult(
            success=False,
            rollback_point_id=point_id,
            start_time=datetime.now(),
        )

        try:
            # 检查回滚点是否存在
            if point_id not in self.rollback_points:
                raise ValueError(f"回滚点不存在: {point_id}")

            rollback_point = self.rollback_points[point_id]

            # 验证备份
            if verify_before:
                if not self._verify_backup(rollback_point.backup_info):
                    raise RuntimeError("备份验证失败")

            # 执行回滚
            if self.config.strategy == RollbackStrategy.IMMEDIATE:
                success = self._immediate_rollback(rollback_point, dry_run)
            elif self.config.strategy == RollbackStrategy.GRACEFUL:
                success = self._graceful_rollback(rollback_point, dry_run)
            elif self.config.strategy == RollbackStrategy.CONDITIONAL:
                success = self._conditional_rollback(rollback_point, dry_run)
            else:
                raise ValueError(f"不支持的回滚策略: {self.config.strategy}")

            result.success = success

            if success:
                logger.info("回滚成功: %s", point_id)
                self.rollback_status = RollbackStatus.COMPLETED
            else:
                logger.error("回滚失败: %s", point_id)
                self.rollback_status = RollbackStatus.FAILED

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("回滚过程中出现异常: %s", e)
            result.error_message = str(e)
            self.rollback_status = RollbackStatus.FAILED

        finally:
            result.end_time = datetime.now()

            # 重置状态（如果不是手动策略）
            if self.config.strategy != RollbackStrategy.MANUAL:
                self.rollback_status = RollbackStatus.READY

        return result

    def _create_backup(self, point_id: str, backup_type: BackupType) -> BackupInfo:
        """创建备份"""
        backup_path = self.backup_root / f"{point_id}_{backup_type.value}"

        if backup_type == BackupType.FULL:
            return self._create_full_backup(point_id, backup_path)
        if backup_type == BackupType.INCREMENTAL:
            return self._create_incremental_backup(point_id, backup_path)
        if backup_type == BackupType.DIFFERENTIAL:
            return self._create_differential_backup(point_id, backup_path)
        if backup_type == BackupType.SNAPSHOT:
            return self._create_snapshot_backup(point_id, backup_path)
        raise ValueError(f"不支持的备份类型: {backup_type}")

    def _create_full_backup(self, point_id: str, backup_path: Path) -> BackupInfo:
        """创建完整备份"""
        logger.info("创建完整备份...")

        # 排除模式
        exclude_patterns = [
            "__pycache__",
            "*.pyc",
            ".git",
            "node_modules",
            "venv",
            ".venv",
            "backups",
            ".pytest_cache",
            ".coverage",
            "*.log",
        ]

        file_count = 0
        total_size = 0

        # 创建ZIP备份
        zip_path = backup_path.with_suffix(".zip")

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for file_path in self.project_root.rglob("*"):
                if file_path.is_file():
                    # 检查是否应该排除
                    relative_path = file_path.relative_to(self.project_root)

                    should_exclude = False
                    for pattern in exclude_patterns:
                        if pattern.startswith("*"):
                            if str(relative_path).endswith(pattern[1:]):
                                should_exclude = True
                                break
                        elif pattern in str(relative_path):
                            should_exclude = True
                            break

                    if not should_exclude:
                        zipf.write(file_path, relative_path)
                        file_count += 1
                        total_size += file_path.stat().st_size

        # 计算校验和
        checksum = self._calculate_file_checksum(zip_path)

        backup_info = BackupInfo(
            backup_id=point_id,
            backup_type=BackupType.FULL,
            backup_path=str(zip_path),
            created_at=datetime.now(),
            size_bytes=total_size,
            file_count=file_count,
            checksum=checksum,
            metadata={
                "exclude_patterns": exclude_patterns,
                "compression": "ZIP_DEFLATED",
            },
        )

        logger.info("完整备份创建完成: %s 文件, %s 字节", file_count, total_size)
        return backup_info

    def _create_incremental_backup(self, point_id: str, backup_path: Path) -> BackupInfo:
        """创建增量备份"""
        logger.info("创建增量备份...")

        # 获取上一个备份点
        last_backup_time = self._get_last_backup_time()

        file_count = 0
        total_size = 0

        # 创建ZIP备份
        zip_path = backup_path.with_suffix(".zip")

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for file_path in self.project_root.rglob("*"):
                if file_path.is_file():
                    # 只备份修改时间晚于上次备份的文件
                    if file_path.stat().st_mtime > last_backup_time.timestamp():
                        relative_path = file_path.relative_to(self.project_root)
                        zipf.write(file_path, relative_path)
                        file_count += 1
                        total_size += file_path.stat().st_size

        checksum = self._calculate_file_checksum(zip_path)

        backup_info = BackupInfo(
            backup_id=point_id,
            backup_type=BackupType.INCREMENTAL,
            backup_path=str(zip_path),
            created_at=datetime.now(),
            size_bytes=total_size,
            file_count=file_count,
            checksum=checksum,
            metadata={
                "base_backup_time": last_backup_time.isoformat(),
                "compression": "ZIP_DEFLATED",
            },
        )

        logger.info("增量备份创建完成: %s 文件, %s 字节", file_count, total_size)
        return backup_info

    def _create_differential_backup(self, point_id: str, backup_path: Path) -> BackupInfo:
        """创建差异备份"""
        # 差异备份的实现类似于增量备份，但基准点不同
        return self._create_incremental_backup(point_id, backup_path)

    def _create_snapshot_backup(self, point_id: str, backup_path: Path) -> BackupInfo:
        """创建快照备份"""
        # 快照备份可以使用硬链接或符号链接来节省空间
        return self._create_full_backup(point_id, backup_path)

    def _immediate_rollback(self, rollback_point: RollbackPoint, dry_run: bool) -> bool:
        """立即回滚"""
        logger.info("执行立即回滚...")

        try:
            if not dry_run:
                # 停止相关服务
                self._stop_services()

            # 恢复文件
            success = self._restore_files(rollback_point.backup_info, dry_run)

            if success and not dry_run:
                # 恢复配置
                self._restore_config(rollback_point.config_snapshot)

                # 重启服务
                self._start_services()

            return success

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("立即回滚失败: %s", e)
            return False

    def _graceful_rollback(self, rollback_point: RollbackPoint, dry_run: bool) -> bool:
        """优雅回滚"""
        logger.info("执行优雅回滚...")

        try:
            # 创建临时目录
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir)

                # 先恢复到临时目录
                if not self._restore_files_to_directory(
                    rollback_point.backup_info,
                    temp_path,
                    dry_run,
                ):
                    return False

                if not dry_run:
                    # 验证恢复的文件
                    if not self._verify_restored_files(temp_path):
                        logger.error("恢复文件验证失败")
                        return False

                    # 优雅地替换文件
                    return self._graceful_file_replacement(temp_path)

            return True

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("优雅回滚失败: %s", e)
            return False

    def _conditional_rollback(self, rollback_point: RollbackPoint, dry_run: bool) -> bool:
        """条件回滚"""
        logger.info("执行条件回滚...")

        # 检查回滚条件
        conditions = [
            self._check_system_health(),
            self._check_data_consistency(),
            self._check_service_availability(),
        ]

        if not all(conditions):
            logger.warning("回滚条件不满足，跳过回滚")
            return False

        # 执行优雅回滚
        return self._graceful_rollback(rollback_point, dry_run)

    def _restore_files(self, backup_info: BackupInfo, dry_run: bool) -> bool:
        """恢复文件"""
        logger.info("恢复文件从备份: %s", backup_info.backup_path)

        try:
            backup_path = Path(backup_info.backup_path)

            if not backup_path.exists():
                logger.error("备份文件不存在: %s", backup_path)
                return False

            if dry_run:
                logger.info("DRY RUN: 模拟文件恢复")
                return True

            # 解压备份文件
            with zipfile.ZipFile(backup_path, "r") as zipf:
                zipf.extractall(self.project_root)

            logger.info("文件恢复完成")
            return True

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("文件恢复失败: %s", e)
            return False

    def _restore_files_to_directory(
        self, backup_info: BackupInfo, target_dir: Path, dry_run: bool
    ) -> bool:
        """恢复文件到指定目录"""
        try:
            backup_path = Path(backup_info.backup_path)

            if dry_run:
                logger.info("DRY RUN: 模拟恢复文件到 %s", target_dir)
                return True

            with zipfile.ZipFile(backup_path, "r") as zipf:
                zipf.extractall(target_dir)

            return True

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("恢复文件到目录失败: %s", e)
            return False

    def _graceful_file_replacement(self, source_dir: Path) -> bool:
        """优雅地替换文件"""
        try:
            # 创建临时备份
            temp_backup = self.project_root.parent / f"{self.project_root.name}_temp_backup"

            # 移动当前文件到临时位置
            shutil.move(str(self.project_root), str(temp_backup))

            try:
                # 移动恢复的文件到目标位置
                shutil.move(str(source_dir), str(self.project_root))

                # 删除临时备份
                shutil.rmtree(temp_backup)

                return True

            except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
                # 恢复失败，还原原始文件
                if self.project_root.exists():
                    shutil.rmtree(self.project_root)
                shutil.move(str(temp_backup), str(self.project_root))
                raise e

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("优雅文件替换失败: %s", e)
            return False

    def _verify_backup(self, backup_info: BackupInfo) -> bool:
        """验证备份"""
        logger.info("验证备份: %s", backup_info.backup_id)

        try:
            backup_path = Path(backup_info.backup_path)

            # 检查文件是否存在
            if not backup_path.exists():
                logger.error("备份文件不存在")
                return False

            # 验证校验和
            current_checksum = self._calculate_file_checksum(backup_path)
            if current_checksum != backup_info.checksum:
                logger.error("备份文件校验和不匹配")
                return False

            # 验证ZIP文件完整性
            if backup_path.suffix == ".zip":
                try:
                    with zipfile.ZipFile(backup_path, "r") as zipf:
                        # 测试ZIP文件
                        bad_files = zipf.testzip()
                        if bad_files:
                            logger.error("ZIP文件损坏: %s", bad_files)
                            return False
                except zipfile.BadZipFile:
                    logger.error("ZIP文件格式错误")
                    return False

            logger.info("备份验证通过")
            return True

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("备份验证失败: %s", e)
            return False

    def _verify_restored_files(self, restored_dir: Path) -> bool:
        """验证恢复的文件"""
        try:
            # 检查关键文件是否存在
            critical_files = [
                "requirements.txt",
                "main.py",
                "config",
                "src",
            ]

            for file_name in critical_files:
                file_path = restored_dir / file_name
                if not file_path.exists():
                    logger.warning("关键文件/目录不存在: %s", file_name)

            # 检查Python语法
            python_files = list(restored_dir.rglob("*.py"))
            for py_file in python_files[:10]:  # 只检查前10个文件
                try:
                    with open(py_file, encoding="utf-8") as f:
                        compile(f.read(), str(py_file), "exec")
                except SyntaxError as e:
                    logger.error("Python语法错误 %s: %s", py_file, e)
                    return False

            return True

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("恢复文件验证失败: %s", e)
            return False

    def _capture_config_snapshot(self) -> dict[str, Any]:
        """捕获配置快照"""
        config_snapshot = {}

        try:
            # 捕获环境变量
            import os

            config_snapshot["environment"] = dict(os.environ)

            # 捕获配置文件
            config_files = [
                "config.json",
                "settings.py",
                ".env",
                "docker-compose.yml",
            ]

            config_snapshot["files"] = {}
            for config_file in config_files:
                config_path = self.project_root / config_file
                if config_path.exists():
                    with open(config_path, encoding="utf-8") as f:
                        config_snapshot["files"][config_file] = f.read()

            return config_snapshot

        except (OSError, TypeError, ValueError, AttributeError) as e:
            logger.warning("捕获配置快照失败: %s", e)
            return {}

    def _restore_config(self, config_snapshot: dict[str, Any]):
        """恢复配置"""
        try:
            # 恢复配置文件
            if "files" in config_snapshot:
                for file_name, content in config_snapshot["files"].items():
                    config_path = self.project_root / file_name
                    with open(config_path, "w", encoding="utf-8") as f:
                        f.write(content)

            logger.info("配置恢复完成")

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("配置恢复失败: %s", e)

    def _get_current_dependencies(self) -> list[str]:
        """获取当前依赖"""
        dependencies = []

        try:
            # 读取requirements.txt
            req_file = self.project_root / "requirements.txt"
            if req_file.exists():
                with open(req_file, encoding="utf-8") as f:
                    dependencies = [line.strip() for line in f if line.strip()]

        except (OSError, TypeError, ValueError) as e:
            logger.warning("获取依赖失败: %s", e)

        return dependencies

    def _stop_services(self):
        """停止服务"""
        logger.info("停止相关服务...")
        # 这里可以添加停止服务的逻辑

    def _start_services(self):
        """启动服务"""
        logger.info("启动相关服务...")
        # 这里可以添加启动服务的逻辑

    def _check_system_health(self) -> bool:
        """检查系统健康状态"""
        # 这里可以添加系统健康检查逻辑
        return True

    def _check_data_consistency(self) -> bool:
        """检查数据一致性"""
        # 这里可以添加数据一致性检查逻辑
        return True

    def _check_service_availability(self) -> bool:
        """检查服务可用性"""
        # 这里可以添加服务可用性检查逻辑
        return True

    def _generate_point_id(self) -> str:
        """生成回滚点ID"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"rollback_{timestamp}"

    def _calculate_file_checksum(self, file_path: Path) -> str:
        """计算文件校验和"""
        hash_md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()

    def _get_last_backup_time(self) -> datetime:
        """获取最后备份时间"""
        if not self.rollback_points:
            return datetime.now() - timedelta(days=1)

        last_point = max(
            self.rollback_points.values(),
            key=lambda p: p.created_at,
        )
        return last_point.created_at

    def _save_rollback_point(self, rollback_point: RollbackPoint):
        """保存回滚点"""
        metadata_file = self.metadata_dir / f"{rollback_point.point_id}.json"

        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(asdict(rollback_point), f, indent=2, ensure_ascii=False, default=str)

    def _load_rollback_points(self):
        """加载回滚点"""
        try:
            for metadata_file in self.metadata_dir.glob("*.json"):
                with open(metadata_file, encoding="utf-8") as f:
                    data = json.load(f)

                # 重建对象
                backup_info = BackupInfo(**data["backup_info"])
                rollback_point = RollbackPoint(
                    point_id=data["point_id"],
                    created_at=datetime.fromisoformat(data["created_at"]),
                    description=data["description"],
                    backup_info=backup_info,
                    config_snapshot=data["config_snapshot"],
                    migration_state=data["migration_state"],
                    dependencies=data.get("dependencies", []),
                )

                self.rollback_points[rollback_point.point_id] = rollback_point

            logger.info("加载了 %s 个回滚点", len(self.rollback_points))

        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
            KeyError,
        ) as e:
            logger.warning("加载回滚点失败: %s", e)

    def _cleanup_old_rollback_points(self):
        """清理旧的回滚点"""
        try:
            # 按时间排序
            sorted_points = sorted(
                self.rollback_points.values(),
                key=lambda p: p.created_at,
                reverse=True,
            )

            # 删除超出数量限制的回滚点
            if len(sorted_points) > self.config.max_backup_count:
                points_to_remove = sorted_points[self.config.max_backup_count :]

                for point in points_to_remove:
                    self._remove_rollback_point(point.point_id)

            # 删除超出时间限制的回滚点
            cutoff_time = datetime.now() - timedelta(days=self.config.backup_retention_days)

            for point in sorted_points:
                if point.created_at < cutoff_time:
                    self._remove_rollback_point(point.point_id)

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            logger.warning("清理旧回滚点失败: %s", e)

    def _remove_rollback_point(self, point_id: str):
        """删除回滚点"""
        try:
            if point_id in self.rollback_points:
                rollback_point = self.rollback_points[point_id]

                # 删除备份文件
                backup_path = Path(rollback_point.backup_info.backup_path)
                if backup_path.exists():
                    backup_path.unlink()

                # 删除元数据文件
                metadata_file = self.metadata_dir / f"{point_id}.json"
                if metadata_file.exists():
                    metadata_file.unlink()

                # 从内存中删除
                del self.rollback_points[point_id]

                logger.info("删除回滚点: %s", point_id)

        except _RECOVERABLE_ROLLBACK_IO_EXCEPTIONS as e:
            logger.error("删除回滚点失败 %s: %s", point_id, e)

    def list_rollback_points(self) -> list[dict[str, Any]]:
        """列出所有回滚点"""
        points = []

        for point in sorted(
            self.rollback_points.values(), key=lambda p: p.created_at, reverse=True
        ):
            points.append(
                {
                    "point_id": point.point_id,
                    "created_at": point.created_at.isoformat(),
                    "description": point.description,
                    "backup_type": point.backup_info.backup_type.value,
                    "backup_size": point.backup_info.size_bytes,
                    "file_count": point.backup_info.file_count,
                    "is_current": point.point_id == self.current_rollback_point,
                }
            )

        return points

    def get_rollback_status(self) -> dict[str, Any]:
        """获取回滚状态"""
        return {
            "status": self.rollback_status.value,
            "current_point": self.current_rollback_point,
            "total_points": len(self.rollback_points),
            "config": asdict(self.config),
        }
