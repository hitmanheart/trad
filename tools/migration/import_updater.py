"""导入语句更新工具

自动更新代码中的导入语句，将旧的接口导入转换为新的统一接口导入。

主要功能：
1. 检测需要更新的导入语句
2. 生成新的导入语句
3. 更新文件中的导入语句
4. 验证更新后的语法正确性
5. 生成更新报告
"""

import ast
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .code_analyzer import CodeAnalyzer, ImportInfo

logger = logging.getLogger(__name__)


@dataclass
class ImportMapping:
    """导入映射规则"""

    old_module: str
    new_module: str
    old_name: str | None = None
    new_name: str | None = None
    transformation_type: str = "direct"  # direct, wrapper, factory


@dataclass
class UpdateResult:
    """更新结果"""

    file_path: str
    success: bool
    old_imports: list[str]
    new_imports: list[str]
    error_message: str | None = None
    backup_path: str | None = None


class ImportUpdater:
    """导入语句更新器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.import_mappings = self._create_import_mappings()
        self.dry_run = False
        self.create_backup = True

    def _create_import_mappings(self) -> list[ImportMapping]:
        """创建导入映射规则"""
        mappings = [
            # 数据管理器映射
            ImportMapping(
                old_module="share.data_manager",
                new_module="share.unified_data_manager",
                old_name="IDataManager",
                new_name="IDataManager",
                transformation_type="direct",
            ),
            ImportMapping(
                old_module="share.data_manager",
                new_module="share.unified_data_manager",
                old_name="DataManager",
                new_name="UnifiedDataManager",
                transformation_type="direct",
            ),

            # 缓存管理器映射
            ImportMapping(
                old_module="share.cache_manager",
                new_module="share.unified_cache_manager",
                old_name="ICacheManager",
                new_name="ICacheManager",
                transformation_type="direct",
            ),
            ImportMapping(
                old_module="share.cache_manager",
                new_module="share.unified_cache_manager",
                old_name="CacheManager",
                new_name="UnifiedCacheManager",
                transformation_type="direct",
            ),

            # 服务注册表映射
            ImportMapping(
                old_module="share.service_registry",
                new_module="share.unified_service_registry",
                old_name="IServiceRegistry",
                new_name="IUnifiedServiceRegistry",
                transformation_type="direct",
            ),
            ImportMapping(
                old_module="share.service_registry",
                new_module="share.unified_service_registry",
                old_name="ServiceRegistry",
                new_name="UnifiedServiceRegistry",
                transformation_type="direct",
            ),

            # 配置管理器映射
            ImportMapping(
                old_module="share.config_manager",
                new_module="share.unified_config_manager",
                old_name="IConfigManager",
                new_name="IConfigManager",
                transformation_type="direct",
            ),
            ImportMapping(
                old_module="share.config_manager",
                new_module="share.unified_config_manager",
                old_name="ConfigManager",
                new_name="UnifiedConfigManager",
                transformation_type="direct",
            ),
        ]

        return mappings

    def update_imports_in_file(self, file_path: str) -> UpdateResult:
        """更新单个文件中的导入语句"""
        file_path = Path(file_path)

        try:
            # 读取文件内容
            with open(file_path, encoding="utf-8") as f:
                original_content = f.read()

            # 分析导入语句
            analyzer = CodeAnalyzer(str(self.project_root))
            tree = ast.parse(original_content, filename=str(file_path))
            imports_to_update = analyzer._analyze_imports(tree, str(file_path))

            if not imports_to_update:
                return UpdateResult(
                    file_path=str(file_path),
                    success=True,
                    old_imports=[],
                    new_imports=[],
                    error_message="无需更新导入语句",
                )

            # 更新内容
            updated_content, old_imports, new_imports = self._update_content(
                original_content, imports_to_update,
            )

            # 验证语法
            try:
                ast.parse(updated_content, filename=str(file_path))
            except SyntaxError as e:
                return UpdateResult(
                    file_path=str(file_path),
                    success=False,
                    old_imports=old_imports,
                    new_imports=new_imports,
                    error_message=f"语法错误: {e}",
                )

            # 创建备份
            backup_path = None
            if self.create_backup and not self.dry_run:
                backup_path = self._create_backup(file_path, original_content)

            # 写入更新后的内容
            if not self.dry_run:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(updated_content)

            return UpdateResult(
                file_path=str(file_path),
                success=True,
                old_imports=old_imports,
                new_imports=new_imports,
                backup_path=backup_path,
            )

        except Exception as e:
            logger.error(f"更新文件 {file_path} 时出错: {e}")
            return UpdateResult(
                file_path=str(file_path),
                success=False,
                old_imports=[],
                new_imports=[],
                error_message=str(e),
            )

    def update_imports_in_directory(self, directory: str,
                                  exclude_patterns: list[str] | None = None) -> list[UpdateResult]:
        """更新目录中所有文件的导入语句"""
        directory = Path(directory)
        results = []

        if exclude_patterns is None:
            exclude_patterns = [
                "*/tests/*",
                "*/venv/*",
                "*/node_modules/*",
                "*/__pycache__/*",
                "*.pyc",
            ]

        # 获取所有Python文件
        python_files = []
        for file_path in directory.rglob("*.py"):
            should_exclude = False
            for pattern in exclude_patterns:
                if file_path.match(pattern):
                    should_exclude = True
                    break

            if not should_exclude:
                python_files.append(file_path)

        logger.info(f"找到 {len(python_files)} 个Python文件需要检查")

        # 更新每个文件
        for file_path in python_files:
            result = self.update_imports_in_file(str(file_path))
            results.append(result)

            if result.success and result.old_imports:
                logger.info(f"已更新文件: {file_path}")
            elif not result.success:
                logger.error(f"更新失败: {file_path} - {result.error_message}")

        return results

    def _update_content(
        self,
        content: str,
        imports_to_update: list[ImportInfo],
    ) -> tuple[str, list[str], list[str]]:
        """更新文件内容中的导入语句"""
        lines = content.split("\n")
        old_imports = []
        new_imports = []

        # 按行号倒序处理，避免行号变化影响
        imports_by_line = {}
        for import_info in imports_to_update:
            if import_info.line_number not in imports_by_line:
                imports_by_line[import_info.line_number] = []
            imports_by_line[import_info.line_number].append(import_info)

        # 处理每一行的导入语句
        for line_num in sorted(imports_by_line.keys(), reverse=True):
            line_imports = imports_by_line[line_num]
            line_index = line_num - 1  # 转换为0基索引

            if line_index < len(lines):
                old_line = lines[line_index]
                new_line = self._transform_import_line(old_line, line_imports)

                if new_line != old_line:
                    old_imports.append(old_line.strip())
                    new_imports.append(new_line.strip())
                    lines[line_index] = new_line

        return "\n".join(lines), old_imports, new_imports

    def _transform_import_line(self, line: str, imports: list[ImportInfo]) -> str:
        """转换单行导入语句"""
        transformed_line = line

        for import_info in imports:
            mapping = self._find_mapping(import_info)
            if mapping:
                if import_info.is_from_import:
                    # from module import name
                    old_pattern = f"from {re.escape(import_info.module)} import"
                    new_replacement = f"from {mapping.new_module} import"
                    transformed_line = re.sub(old_pattern, new_replacement, transformed_line)

                    # 更新导入的名称
                    if (
                        mapping.old_name and
                        mapping.new_name and
                        mapping.old_name != mapping.new_name
                    ):
                        if import_info.alias:
                            # from module import old_name as alias
                            # -> from module import new_name as alias
                            old_name_pattern = (
                                f"{re.escape(mapping.old_name)} as {re.escape(import_info.alias)}"
                            )
                            new_name_replacement = f"{mapping.new_name} as {import_info.alias}"
                        else:
                            # from module import old_name -> from module import new_name
                            old_name_pattern = re.escape(mapping.old_name)
                            new_name_replacement = mapping.new_name

                        transformed_line = re.sub(
                            old_name_pattern,
                            new_name_replacement,
                            transformed_line,
                        )
                else:
                    # import module
                    old_pattern = f"import {re.escape(import_info.module)}"
                    new_replacement = f"import {mapping.new_module}"
                    transformed_line = re.sub(old_pattern, new_replacement, transformed_line)

        return transformed_line

    def _find_mapping(self, import_info: ImportInfo) -> ImportMapping | None:
        """查找导入映射规则"""
        for mapping in self.import_mappings:
            if mapping.old_module == import_info.module:
                if mapping.old_name is None or mapping.old_name == import_info.name:
                    return mapping
        return None

    def _create_backup(self, file_path: Path, content: str) -> str:
        """创建文件备份"""
        backup_dir = self.project_root / "backups" / "import_updates"
        backup_dir.mkdir(parents=True, exist_ok=True)

        # 生成备份文件名
        relative_path = file_path.relative_to(self.project_root)
        backup_name = str(relative_path).replace("/", "_").replace("\\", "_")
        backup_path = backup_dir / f"{backup_name}.backup"

        # 写入备份内容
        with open(backup_path, "w", encoding="utf-8") as f:
            f.write(content)

        return str(backup_path)

    def set_dry_run(self, dry_run: bool):
        """设置试运行模式"""
        self.dry_run = dry_run

    def set_create_backup(self, create_backup: bool):
        """设置是否创建备份"""
        self.create_backup = create_backup

    def generate_update_report(self, results: list[UpdateResult]) -> str:
        """生成更新报告"""
        report = []
        report.append("# 导入语句更新报告")
        report.append("")

        # 统计信息
        total_files = len(results)
        successful_updates = len([r for r in results if r.success and r.old_imports])
        failed_updates = len([r for r in results if not r.success])
        no_changes = len([r for r in results if r.success and not r.old_imports])

        report.append("## 统计信息")
        report.append(f"- 总文件数: {total_files}")
        report.append(f"- 成功更新: {successful_updates}")
        report.append(f"- 更新失败: {failed_updates}")
        report.append(f"- 无需更新: {no_changes}")
        report.append("")

        # 成功更新的文件
        if successful_updates > 0:
            report.append("## 成功更新的文件")
            for result in results:
                if result.success and result.old_imports:
                    report.append(f"### {result.file_path}")
                    report.append("**旧导入语句:**")
                    for old_import in result.old_imports:
                        report.append(f"- `{old_import}`")
                    report.append("**新导入语句:**")
                    for new_import in result.new_imports:
                        report.append(f"- `{new_import}`")
                    if result.backup_path:
                        report.append(f"**备份文件:** `{result.backup_path}`")
                    report.append("")

        # 失败的文件
        if failed_updates > 0:
            report.append("## 更新失败的文件")
            for result in results:
                if not result.success:
                    report.append(f"### {result.file_path}")
                    report.append(f"**错误信息:** {result.error_message}")
                    report.append("")

        return "\n".join(report)

    def validate_updated_files(self, results: list[UpdateResult]) -> dict[str, list[str]]:
        """验证更新后的文件"""
        validation_results = {
            "syntax_errors": [],
            "import_errors": [],
            "warnings": [],
        }

        for result in results:
            if result.success and result.old_imports:
                try:
                    # 检查语法
                    with open(result.file_path, encoding="utf-8") as f:
                        content = f.read()

                    ast.parse(content, filename=result.file_path)

                    # 检查导入是否可用（简化检查）
                    if not self._check_imports_available(content):
                        validation_results["import_errors"].append(result.file_path)

                except SyntaxError as e:
                    validation_results["syntax_errors"].append(f"{result.file_path}: {e}")
                except Exception as e:
                    validation_results["warnings"].append(f"{result.file_path}: {e}")

        return validation_results

    def _check_imports_available(self, content: str) -> bool:
        """检查导入是否可用（简化实现）"""
        # 这里可以实现更复杂的导入检查逻辑
        # 例如尝试编译或使用importlib检查模块是否存在
        return True

    def rollback_updates(self, results: list[UpdateResult]) -> list[str]:
        """回滚更新"""
        rollback_errors = []

        for result in results:
            if result.success and result.backup_path and Path(result.backup_path).exists():
                try:
                    # 从备份恢复文件
                    with open(result.backup_path, encoding="utf-8") as f:
                        backup_content = f.read()

                    with open(result.file_path, "w", encoding="utf-8") as f:
                        f.write(backup_content)

                    logger.info(f"已回滚文件: {result.file_path}")

                except Exception as e:
                    error_msg = f"回滚文件 {result.file_path} 失败: {e}"
                    rollback_errors.append(error_msg)
                    logger.error(error_msg)

        return rollback_errors
