"""迁移管理器

统一管理整个迁移过程，包括进度跟踪、状态管理和回滚机制。

主要功能：
1. 迁移流程编排
2. 进度跟踪和状态管理
3. 错误处理和回滚
4. 迁移报告生成
5. 配置管理
"""

import json
import logging
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from .code_analyzer import AnalysisResult, CodeAnalyzer
from .compatibility_checker import CompatibilityChecker, CompatibilityReport
from .import_updater import ImportUpdater, UpdateResult
from .method_call_converter import ConversionResult, MethodCallConverter

logger = logging.getLogger(__name__)


class MigrationStatus(Enum):
    """迁移状态"""

    PENDING = "pending"
    ANALYZING = "analyzing"
    UPDATING_IMPORTS = "updating_imports"
    CONVERTING_CALLS = "converting_calls"
    CHECKING_COMPATIBILITY = "checking_compatibility"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class MigrationStep(Enum):
    """迁移步骤"""

    ANALYSIS = "analysis"
    IMPORT_UPDATE = "import_update"
    CALL_CONVERSION = "call_conversion"
    COMPATIBILITY_CHECK = "compatibility_check"
    VALIDATION = "validation"


@dataclass
class MigrationConfig:
    """迁移配置"""

    project_root: str
    target_directories: list[str] = None
    exclude_patterns: list[str] = None
    dry_run: bool = False
    create_backup: bool = True
    check_performance: bool = False
    auto_fix_issues: bool = False
    rollback_on_failure: bool = True
    max_retries: int = 3
    batch_size: int = 10


@dataclass
class MigrationProgress:
    """迁移进度"""

    current_step: MigrationStep
    current_status: MigrationStatus
    total_files: int = 0
    processed_files: int = 0
    successful_files: int = 0
    failed_files: int = 0
    start_time: datetime | None = None
    end_time: datetime | None = None
    error_message: str | None = None


@dataclass
class MigrationResult:
    """迁移结果"""

    success: bool
    config: MigrationConfig
    progress: MigrationProgress
    analysis_result: AnalysisResult | None = None
    import_results: list[UpdateResult] = None
    conversion_results: list[ConversionResult] = None
    compatibility_report: CompatibilityReport | None = None
    backup_path: str | None = None
    rollback_info: dict[str, Any] | None = None


class MigrationManager:
    """迁移管理器"""

    def __init__(self, config: MigrationConfig):
        self.config = config
        self.project_root = Path(config.project_root)
        self.progress = MigrationProgress(
            current_step=MigrationStep.ANALYSIS,
            current_status=MigrationStatus.PENDING,
        )
        self.result = MigrationResult(
            success=False,
            config=config,
            progress=self.progress,
        )

        # 初始化工具
        self.analyzer = CodeAnalyzer(config.project_root)
        self.import_updater = ImportUpdater(config.project_root)
        self.call_converter = MethodCallConverter(config.project_root)
        self.compatibility_checker = CompatibilityChecker(config.project_root)

        # 设置工具配置
        self.import_updater.set_dry_run(config.dry_run)
        self.import_updater.set_create_backup(config.create_backup)
        self.call_converter.set_dry_run(config.dry_run)

        # 状态文件路径
        self.state_file = self.project_root / ".migration_state.json"
        self.backup_dir = self.project_root / "backups" / "migration"

    def start_migration(self) -> MigrationResult:
        """开始迁移过程"""
        logger.info("开始迁移过程...")

        self.progress.start_time = datetime.now()
        self.progress.current_status = MigrationStatus.ANALYZING

        try:
            # 创建备份
            if self.config.create_backup:
                self.result.backup_path = self._create_full_backup()

            # 保存初始状态
            self._save_state()

            # 执行迁移步骤
            success = self._execute_migration_steps()

            if success:
                self.progress.current_status = MigrationStatus.COMPLETED
                self.result.success = True
                logger.info("迁移完成")
            else:
                self.progress.current_status = MigrationStatus.FAILED
                if self.config.rollback_on_failure:
                    self._rollback_migration()
                logger.error("迁移失败")

        except Exception as e:
            logger.error(f"迁移过程中出现异常: {e}")
            self.progress.error_message = str(e)
            self.progress.current_status = MigrationStatus.FAILED

            if self.config.rollback_on_failure:
                self._rollback_migration()

        finally:
            self.progress.end_time = datetime.now()
            self._save_state()

        return self.result

    def _execute_migration_steps(self) -> bool:
        """执行迁移步骤"""
        steps = [
            (MigrationStep.ANALYSIS, self._step_analyze_code),
            (MigrationStep.IMPORT_UPDATE, self._step_update_imports),
            (MigrationStep.CALL_CONVERSION, self._step_convert_calls),
            (MigrationStep.COMPATIBILITY_CHECK, self._step_check_compatibility),
            (MigrationStep.VALIDATION, self._step_validate_results),
        ]

        for step, step_function in steps:
            logger.info(f"执行步骤: {step.value}")
            self.progress.current_step = step
            self._save_state()

            try:
                if not step_function():
                    logger.error(f"步骤 {step.value} 失败")
                    return False

                logger.info(f"步骤 {step.value} 完成")

            except Exception as e:
                logger.error(f"步骤 {step.value} 出现异常: {e}")
                self.progress.error_message = str(e)
                return False

        return True

    def _step_analyze_code(self) -> bool:
        """步骤1: 分析代码"""
        logger.info("分析代码库...")

        try:
            self.result.analysis_result = self.analyzer.analyze_codebase(
                exclude_patterns=self.config.exclude_patterns,
            )

            self.progress.total_files = len(self.result.analysis_result.files_to_migrate)

            if self.progress.total_files == 0:
                logger.info("没有文件需要迁移")
                return True

            logger.info(f"发现 {self.progress.total_files} 个文件需要迁移")
            return True

        except Exception as e:
            logger.error(f"代码分析失败: {e}")
            return False

    def _step_update_imports(self) -> bool:
        """步骤2: 更新导入语句"""
        if not self.result.analysis_result or not self.result.analysis_result.files_to_migrate:
            logger.info("跳过导入更新步骤")
            return True

        logger.info("更新导入语句...")

        try:
            # 批量处理文件
            files_to_process = self.result.analysis_result.files_to_migrate
            self.result.import_results = []

            for i in range(0, len(files_to_process), self.config.batch_size):
                batch = files_to_process[i:i + self.config.batch_size]

                for file_path in batch:
                    result = self.import_updater.update_imports_in_file(file_path)
                    self.result.import_results.append(result)

                    self.progress.processed_files += 1
                    if result.success:
                        self.progress.successful_files += 1
                    else:
                        self.progress.failed_files += 1

                    self._save_state()

                # 批次间暂停
                time.sleep(0.1)

            # 检查结果
            failed_updates = [r for r in self.result.import_results if not r.success]
            if failed_updates and not self.config.dry_run:
                logger.warning(f"{len(failed_updates)} 个文件导入更新失败")

                if len(failed_updates) > len(self.result.import_results) * 0.5:
                    logger.error("超过50%的文件更新失败，停止迁移")
                    return False

            return True

        except Exception as e:
            logger.error(f"导入更新失败: {e}")
            return False

    def _step_convert_calls(self) -> bool:
        """步骤3: 转换方法调用"""
        if not self.result.analysis_result or not self.result.analysis_result.files_to_migrate:
            logger.info("跳过方法调用转换步骤")
            return True

        logger.info("转换方法调用...")

        try:
            files_to_process = self.result.analysis_result.files_to_migrate
            self.result.conversion_results = []

            for file_path in files_to_process:
                result = self.call_converter.convert_method_calls_in_file(file_path)
                self.result.conversion_results.append(result)

                if not result.success:
                    logger.warning(f"文件 {file_path} 方法调用转换失败: {result.error_message}")

            # 检查结果
            failed_conversions = [r for r in self.result.conversion_results if not r.success]
            if failed_conversions and not self.config.dry_run:
                logger.warning(f"{len(failed_conversions)} 个文件方法调用转换失败")

                if len(failed_conversions) > len(self.result.conversion_results) * 0.3:
                    logger.error("超过30%的文件转换失败，停止迁移")
                    return False

            return True

        except Exception as e:
            logger.error(f"方法调用转换失败: {e}")
            return False

    def _step_check_compatibility(self) -> bool:
        """步骤4: 检查兼容性"""
        logger.info("检查兼容性...")

        try:
            self.result.compatibility_report = self.compatibility_checker.check_compatibility(
                check_performance=self.config.check_performance,
            )

            # 检查严重问题
            error_issues = [
                issue for issue in self.result.compatibility_report.issues
                if issue.severity == "error"
            ]

            if error_issues:
                logger.error(f"发现 {len(error_issues)} 个严重兼容性问题")

                if self.config.auto_fix_issues:
                    logger.info("尝试自动修复兼容性问题...")
                    fixed_issues = self.compatibility_checker.fix_compatibility_issues(
                        self.result.compatibility_report,
                    )
                    logger.info(f"自动修复了 {len(fixed_issues)} 个问题")

                # 重新检查
                remaining_errors = [
                    issue for issue in self.result.compatibility_report.issues
                    if issue.severity == "error"
                ]

                if remaining_errors:
                    logger.error(f"仍有 {len(remaining_errors)} 个严重问题未解决")
                    return False

            return True

        except Exception as e:
            logger.error(f"兼容性检查失败: {e}")
            return False

    def _step_validate_results(self) -> bool:
        """步骤5: 验证结果"""
        logger.info("验证迁移结果...")

        try:
            # 验证导入更新
            if self.result.import_results:
                validation_results = self.import_updater.validate_updated_files(
                    self.result.import_results,
                )

                if validation_results["syntax_errors"]:
                    logger.error(f"发现语法错误: {validation_results['syntax_errors']}")
                    return False

                if validation_results["import_errors"]:
                    logger.warning(f"发现导入错误: {validation_results['import_errors']}")

            # 验证方法调用转换
            if self.result.conversion_results:
                validation_results = self.call_converter.validate_conversions(
                    self.result.conversion_results,
                )

                if validation_results["syntax_errors"]:
                    logger.error(f"发现语法错误: {validation_results['syntax_errors']}")
                    return False

            # 运行测试（如果配置了）
            if hasattr(self.config, "run_tests") and self.config.run_tests:
                if not self._run_tests():
                    logger.error("测试失败")
                    return False

            return True

        except Exception as e:
            logger.error(f"结果验证失败: {e}")
            return False

    def _run_tests(self) -> bool:
        """运行测试"""
        # 这里可以集成测试运行逻辑
        return True

    def _create_full_backup(self) -> str:
        """创建完整备份"""
        logger.info("创建完整备份...")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"migration_backup_{timestamp}"
        backup_path = self.backup_dir / backup_name

        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)

            # 复制整个项目（排除某些目录）
            exclude_patterns = [
                "__pycache__",
                ".git",
                "node_modules",
                "venv",
                ".venv",
                "backups",
            ]

            shutil.copytree(
                self.project_root,
                backup_path,
                ignore=shutil.ignore_patterns(*exclude_patterns),
            )

            logger.info(f"备份创建完成: {backup_path}")
            return str(backup_path)

        except Exception as e:
            logger.error(f"创建备份失败: {e}")
            raise

    def _rollback_migration(self):
        """回滚迁移"""
        logger.info("开始回滚迁移...")

        try:
            self.progress.current_status = MigrationStatus.ROLLED_BACK

            # 回滚导入更新
            if self.result.import_results:
                rollback_errors = self.import_updater.rollback_updates(
                    self.result.import_results,
                )
                if rollback_errors:
                    logger.warning(f"导入回滚出现错误: {rollback_errors}")

            # 从完整备份恢复（如果存在）
            if self.result.backup_path and Path(self.result.backup_path).exists():
                logger.info("从完整备份恢复...")
                self._restore_from_backup(self.result.backup_path)

            self.result.rollback_info = {
                "rollback_time": datetime.now().isoformat(),
                "rollback_reason": self.progress.error_message,
                "backup_used": self.result.backup_path,
            }

            logger.info("回滚完成")

        except Exception as e:
            logger.error(f"回滚失败: {e}")

    def _restore_from_backup(self, backup_path: str):
        """从备份恢复"""
        backup_path = Path(backup_path)

        if not backup_path.exists():
            raise FileNotFoundError(f"备份路径不存在: {backup_path}")

        # 创建临时目录
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / "current"

            # 备份当前状态
            shutil.move(str(self.project_root), str(temp_path))

            try:
                # 恢复备份
                shutil.move(str(backup_path), str(self.project_root))
                logger.info("从备份恢复成功")

            except Exception as e:
                # 恢复失败，还原当前状态
                shutil.move(str(temp_path), str(self.project_root))
                raise e

    def _save_state(self):
        """保存迁移状态"""
        try:
            state_data = {
                "progress": asdict(self.progress),
                "config": asdict(self.config),
                "timestamp": datetime.now().isoformat(),
            }

            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump(state_data, f, indent=2, ensure_ascii=False, default=str)

        except Exception as e:
            logger.warning(f"保存状态失败: {e}")

    def load_state(self) -> bool:
        """加载迁移状态"""
        try:
            if not self.state_file.exists():
                return False

            with open(self.state_file, encoding="utf-8") as f:
                state_data = json.load(f)

            # 恢复进度状态
            progress_data = state_data.get("progress", {})
            for key, value in progress_data.items():
                if hasattr(self.progress, key):
                    setattr(self.progress, key, value)

            logger.info("迁移状态加载成功")
            return True

        except Exception as e:
            logger.warning(f"加载状态失败: {e}")
            return False

    def generate_migration_report(self) -> str:
        """生成迁移报告"""
        lines = []
        lines.append("# 迁移报告")
        lines.append("")
        lines.append(f"**生成时间:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("")

        # 基本信息
        lines.append("## 基本信息")
        lines.append(f"- 项目路径: {self.config.project_root}")
        lines.append(f"- 迁移状态: {self.progress.current_status.value}")
        lines.append(f"- 当前步骤: {self.progress.current_step.value}")

        if self.progress.start_time:
            lines.append(f"- 开始时间: {self.progress.start_time.strftime('%Y-%m-%d %H:%M:%S')}")

        if self.progress.end_time:
            lines.append(f"- 结束时间: {self.progress.end_time.strftime('%Y-%m-%d %H:%M:%S')}")
            duration = self.progress.end_time - self.progress.start_time
            lines.append(f"- 耗时: {duration}")

        lines.append("")

        # 进度统计
        lines.append("## 进度统计")
        lines.append(f"- 总文件数: {self.progress.total_files}")
        lines.append(f"- 已处理: {self.progress.processed_files}")
        lines.append(f"- 成功: {self.progress.successful_files}")
        lines.append(f"- 失败: {self.progress.failed_files}")

        if self.progress.total_files > 0:
            success_rate = self.progress.successful_files / self.progress.total_files * 100
            lines.append(f"- 成功率: {success_rate:.1f}%")

        lines.append("")

        # 分析结果
        if self.result.analysis_result:
            lines.append("## 代码分析结果")
            analysis = self.result.analysis_result
            lines.append(f"- 复杂度分数: {analysis.complexity_score}/100")
            lines.append(f"- 需要更新的导入: {len(analysis.imports_to_update)}")
            lines.append(f"- 需要转换的方法调用: {len(analysis.method_calls_to_convert)}")
            lines.append(f"- 依赖关系: {len(analysis.dependencies)}")

            if analysis.potential_issues:
                lines.append("### 潜在问题")
                for issue in analysis.potential_issues[:5]:  # 只显示前5个
                    lines.append(f"- {issue}")

            lines.append("")

        # 导入更新结果
        if self.result.import_results:
            lines.append("## 导入更新结果")
            successful_imports = len([
                r for r in self.result.import_results
                if r.success and r.old_imports
            ])
            failed_imports = len([r for r in self.result.import_results if not r.success])

            lines.append(f"- 成功更新: {successful_imports}")
            lines.append(f"- 更新失败: {failed_imports}")
            lines.append("")

        # 方法调用转换结果
        if self.result.conversion_results:
            lines.append("## 方法调用转换结果")
            total_conversions = sum(
                r.conversions_made
                for r in self.result.conversion_results
                if r.success
            )
            failed_conversions = len([r for r in self.result.conversion_results if not r.success])

            lines.append(f"- 总转换数: {total_conversions}")
            lines.append(f"- 转换失败: {failed_conversions}")
            lines.append("")

        # 兼容性检查结果
        if self.result.compatibility_report:
            lines.append("## 兼容性检查结果")
            report = self.result.compatibility_report
            lines.append(f"- 检查项: {report.total_checks}")
            lines.append(f"- 通过: {report.passed_checks}")
            lines.append(f"- 成功率: {report.passed_checks/report.total_checks*100:.1f}%")

            error_count = len([i for i in report.issues if i.severity == "error"])
            warning_count = len([i for i in report.issues if i.severity == "warning"])

            lines.append(f"- 错误: {error_count}")
            lines.append(f"- 警告: {warning_count}")
            lines.append("")

        # 错误信息
        if self.progress.error_message:
            lines.append("## 错误信息")
            lines.append("```")
            lines.append(self.progress.error_message)
            lines.append("```")
            lines.append("")

        # 回滚信息
        if self.result.rollback_info:
            lines.append("## 回滚信息")
            rollback = self.result.rollback_info
            lines.append(f"- 回滚时间: {rollback.get('rollback_time')}")
            lines.append(f"- 回滚原因: {rollback.get('rollback_reason')}")
            if rollback.get("backup_used"):
                lines.append(f"- 使用备份: {rollback.get('backup_used')}")
            lines.append("")

        return "\n".join(lines)

    def cleanup(self):
        """清理迁移过程中的临时文件"""
        try:
            if self.state_file.exists():
                self.state_file.unlink()

            # 清理旧的备份文件（保留最近的5个）
            if self.backup_dir.exists():
                backup_files = sorted(
                    self.backup_dir.glob("migration_backup_*"),
                    key=lambda x: x.stat().st_mtime,
                    reverse=True,
                )

                for backup_file in backup_files[5:]:
                    if backup_file.is_dir():
                        shutil.rmtree(backup_file)
                    else:
                        backup_file.unlink()

            logger.info("清理完成")

        except Exception as e:
            logger.warning(f"清理失败: {e}")

    def get_migration_status(self) -> dict[str, Any]:
        """获取迁移状态"""
        return {
            "status": self.progress.current_status.value,
            "step": self.progress.current_step.value,
            "progress": {
                "total_files": self.progress.total_files,
                "processed_files": self.progress.processed_files,
                "successful_files": self.progress.successful_files,
                "failed_files": self.progress.failed_files,
            },
            "start_time": (
                self.progress.start_time.isoformat()
                if self.progress.start_time else None
            ),
            "error_message": self.progress.error_message,
        }
