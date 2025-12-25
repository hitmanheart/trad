"""代码分析器

分析代码库中需要迁移的代码，检测依赖关系、接口使用情况和潜在的兼容性问题。

主要功能：
1. 扫描代码库中的导入语句
2. 检测接口使用情况
3. 分析依赖关系
4. 识别需要迁移的文件
5. 评估迁移复杂度
"""

import ast
import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ImportInfo:
    """导入信息"""

    module: str
    name: str | None = None
    alias: str | None = None
    file_path: str = ""
    line_number: int = 0
    is_from_import: bool = False


@dataclass
class MethodCallInfo:
    """方法调用信息"""

    object_name: str
    method_name: str
    file_path: str
    line_number: int
    column: int
    context: str = ""


@dataclass
class DependencyInfo:
    """依赖信息"""

    source_file: str
    target_module: str
    dependency_type: str  # 'import', 'method_call', 'inheritance'
    line_number: int
    details: dict[str, Any]


@dataclass
class AnalysisResult:
    """分析结果"""

    total_files: int
    files_to_migrate: list[str]
    imports_to_update: list[ImportInfo]
    method_calls_to_convert: list[MethodCallInfo]
    dependencies: list[DependencyInfo]
    complexity_score: float
    migration_order: list[str]
    potential_issues: list[str]


class CodeAnalyzer:
    """代码分析器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.target_interfaces = {
            "IDataManager",
            "ICacheManager",
            "IServiceRegistry",
            "IConfigManager",
            "IUnifiedServiceRegistry",
        }
        self.legacy_modules = {
            "share.data_manager",
            "share.cache_manager",
            "share.service_registry",
            "share.config_manager",
        }
        self.new_modules = {
            "share.unified_data_manager",
            "share.unified_cache_manager",
            "share.unified_service_registry",
            "share.unified_config_manager",
        }

    def analyze_codebase(self, exclude_patterns: list[str] | None = None) -> AnalysisResult:
        """分析整个代码库"""
        logger.info("开始分析代码库...")

        if exclude_patterns is None:
            exclude_patterns = [
                "*/tests/*",
                "*/venv/*",
                "*/node_modules/*",
                "*/__pycache__/*",
                "*.pyc",
            ]

        # 获取所有Python文件
        python_files = self._get_python_files(exclude_patterns)
        logger.info(f"找到 {len(python_files)} 个Python文件")

        # 分析每个文件
        imports_to_update = []
        method_calls_to_convert = []
        dependencies = []
        files_to_migrate = []
        potential_issues = []

        for file_path in python_files:
            try:
                file_analysis = self._analyze_file(file_path)

                if file_analysis["needs_migration"]:
                    files_to_migrate.append(str(file_path))
                    imports_to_update.extend(file_analysis["imports"])
                    method_calls_to_convert.extend(file_analysis["method_calls"])
                    dependencies.extend(file_analysis["dependencies"])
                    potential_issues.extend(file_analysis["issues"])

            except Exception as e:
                logger.error(f"分析文件 {file_path} 时出错: {e}")
                potential_issues.append(f"无法分析文件 {file_path}: {e}")

        # 计算复杂度分数
        complexity_score = self._calculate_complexity(
            len(files_to_migrate),
            len(imports_to_update),
            len(method_calls_to_convert),
            len(dependencies),
        )

        # 确定迁移顺序
        migration_order = self._determine_migration_order(dependencies, files_to_migrate)

        result = AnalysisResult(
            total_files=len(python_files),
            files_to_migrate=files_to_migrate,
            imports_to_update=imports_to_update,
            method_calls_to_convert=method_calls_to_convert,
            dependencies=dependencies,
            complexity_score=complexity_score,
            migration_order=migration_order,
            potential_issues=potential_issues,
        )

        logger.info(f"分析完成: {len(files_to_migrate)} 个文件需要迁移")
        return result

    def _get_python_files(self, exclude_patterns: list[str]) -> list[Path]:
        """获取所有Python文件"""
        python_files = []

        for file_path in self.project_root.rglob("*.py"):
            # 检查是否应该排除
            should_exclude = False
            for pattern in exclude_patterns:
                if file_path.match(pattern):
                    should_exclude = True
                    break

            if not should_exclude:
                python_files.append(file_path)

        return python_files

    def _analyze_file(self, file_path: Path) -> dict[str, Any]:
        """分析单个文件"""
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            # 解析AST
            tree = ast.parse(content, filename=str(file_path))

            # 分析导入语句
            imports = self._analyze_imports(tree, str(file_path))

            # 分析方法调用
            method_calls = self._analyze_method_calls(tree, str(file_path), content)

            # 分析依赖关系
            dependencies = self._analyze_dependencies(tree, str(file_path))

            # 检查潜在问题
            issues = self._check_potential_issues(tree, str(file_path), content)

            # 判断是否需要迁移
            needs_migration = (
                len(imports) > 0
                or len(method_calls) > 0
                or any(dep.dependency_type in ["import", "method_call"] for dep in dependencies)
            )

            return {
                "needs_migration": needs_migration,
                "imports": imports,
                "method_calls": method_calls,
                "dependencies": dependencies,
                "issues": issues,
            }

        except SyntaxError as e:
            logger.error(f"语法错误在文件 {file_path}: {e}")
            return {
                "needs_migration": False,
                "imports": [],
                "method_calls": [],
                "dependencies": [],
                "issues": [f"语法错误: {e}"],
            }

    def _analyze_imports(self, tree: ast.AST, file_path: str) -> list[ImportInfo]:
        """分析导入语句"""
        imports = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(alias.name.startswith(module) for module in self.legacy_modules):
                        imports.append(
                            ImportInfo(
                                module=alias.name,
                                alias=alias.asname,
                                file_path=file_path,
                                line_number=node.lineno,
                                is_from_import=False,
                            )
                        )

            elif isinstance(node, ast.ImportFrom):
                if node.module and any(
                    node.module.startswith(module) for module in self.legacy_modules
                ):
                    for alias in node.names:
                        imports.append(
                            ImportInfo(
                                module=node.module,
                                name=alias.name,
                                alias=alias.asname,
                                file_path=file_path,
                                line_number=node.lineno,
                                is_from_import=True,
                            )
                        )

        return imports

    def _analyze_method_calls(
        self,
        tree: ast.AST,
        file_path: str,
        content: str,
    ) -> list[MethodCallInfo]:
        """分析方法调用"""
        method_calls = []
        lines = content.split("\n")

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    # 获取对象名
                    object_name = self._get_object_name(node.func.value)
                    method_name = node.func.attr

                    # 检查是否是目标接口的方法调用
                    if self._is_target_method_call(object_name, method_name):
                        context = ""
                        if hasattr(node, "lineno") and node.lineno <= len(lines):
                            context = lines[node.lineno - 1].strip()

                        method_calls.append(
                            MethodCallInfo(
                                object_name=object_name,
                                method_name=method_name,
                                file_path=file_path,
                                line_number=node.lineno,
                                column=node.col_offset,
                                context=context,
                            )
                        )

        return method_calls

    def _analyze_dependencies(self, tree: ast.AST, file_path: str) -> list[DependencyInfo]:
        """分析依赖关系"""
        dependencies = []

        for node in ast.walk(tree):
            # 导入依赖
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module_name = ""
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module_name = alias.name
                elif isinstance(node, ast.ImportFrom) and node.module:
                    module_name = node.module

                if any(module_name.startswith(legacy) for legacy in self.legacy_modules):
                    dependencies.append(
                        DependencyInfo(
                            source_file=file_path,
                            target_module=module_name,
                            dependency_type="import",
                            line_number=node.lineno,
                            details={"module": module_name},
                        )
                    )

            # 继承依赖
            elif isinstance(node, ast.ClassDef):
                for base in node.bases:
                    if isinstance(base, ast.Name) and base.id in self.target_interfaces:
                        dependencies.append(
                            DependencyInfo(
                                source_file=file_path,
                                target_module=base.id,
                                dependency_type="inheritance",
                                line_number=node.lineno,
                                details={"class": node.name, "base": base.id},
                            )
                        )

        return dependencies

    def _check_potential_issues(self, tree: ast.AST, file_path: str, content: str) -> list[str]:
        """检查潜在问题"""
        issues = []

        # 检查循环导入
        if self._has_circular_imports(tree, file_path):
            issues.append(f"可能存在循环导入: {file_path}")

        # 检查动态导入
        if self._has_dynamic_imports(content):
            issues.append(f"存在动态导入，需要手动处理: {file_path}")

        # 检查复杂的方法调用
        complex_calls = self._find_complex_method_calls(tree)
        if complex_calls:
            issues.append(f"存在复杂方法调用，需要仔细检查: {file_path}")

        return issues

    def _get_object_name(self, node: ast.AST) -> str:
        """获取对象名称"""
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return f"{self._get_object_name(node.value)}.{node.attr}"
        return "unknown"

    def _is_target_method_call(self, object_name: str, method_name: str) -> bool:
        """检查是否是目标方法调用"""
        # 检查常见的接口方法
        target_methods = {
            "get_data",
            "save_data",
            "delete_data",  # IDataManager
            "get",
            "set",
            "delete",
            "exists",  # ICacheManager
            "register_service",
            "get_service",
            "list_services",  # IServiceRegistry
            "get_config",
            "set_config",
            "reload_config",  # IConfigManager
        }

        return method_name in target_methods

    def _has_circular_imports(self, tree: ast.AST, file_path: str) -> bool:
        """检查是否有循环导入"""
        # 简化的循环导入检测
        # 实际实现需要更复杂的依赖图分析
        return False

    def _has_dynamic_imports(self, content: str) -> bool:
        """检查是否有动态导入"""
        dynamic_import_patterns = [
            r"__import__\(",
            r"importlib\.import_module\(",
            r"exec\s*\(",
            r"eval\s*\(",
        ]

        for pattern in dynamic_import_patterns:
            if re.search(pattern, content):
                return True

        return False

    def _find_complex_method_calls(self, tree: ast.AST) -> list[str]:
        """查找复杂的方法调用"""
        complex_calls = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                # 检查是否有复杂的参数
                if len(node.args) > 5 or len(node.keywords) > 3:
                    complex_calls.append(f"复杂调用在行 {node.lineno}")

        return complex_calls

    def _calculate_complexity(
        self, files_count: int, imports_count: int, calls_count: int, deps_count: int
    ) -> float:
        """计算迁移复杂度分数"""
        # 权重系数
        weights = {
            "files": 1.0,
            "imports": 0.5,
            "calls": 0.8,
            "deps": 0.6,
        }

        # 计算加权分数
        score = (
            files_count * weights["files"]
            + imports_count * weights["imports"]
            + calls_count * weights["calls"]
            + deps_count * weights["deps"]
        )

        # 归一化到0-100范围
        max_score = 1000  # 假设的最大分数
        normalized_score = min(score / max_score * 100, 100)

        return round(normalized_score, 2)

    def _determine_migration_order(
        self, dependencies: list[DependencyInfo], files_to_migrate: list[str]
    ) -> list[str]:
        """确定迁移顺序"""
        # 构建依赖图
        dependency_graph = defaultdict(set)
        all_files = set(files_to_migrate)

        for dep in dependencies:
            if dep.source_file in all_files:
                # 简化的依赖关系处理
                dependency_graph[dep.source_file].add(dep.target_module)

        # 拓扑排序确定迁移顺序
        ordered_files = []
        remaining_files = set(files_to_migrate)

        while remaining_files:
            # 找到没有依赖的文件
            no_deps_files = []
            for file_path in remaining_files:
                if not dependency_graph[file_path]:
                    no_deps_files.append(file_path)

            if not no_deps_files:
                # 如果有循环依赖，按字母顺序处理
                no_deps_files = [min(remaining_files)]

            # 添加到排序结果
            for file_path in no_deps_files:
                ordered_files.append(file_path)
                remaining_files.remove(file_path)

                # 从其他文件的依赖中移除
                for deps in dependency_graph.values():
                    deps.discard(file_path)

        return ordered_files

    def generate_analysis_report(self, result: AnalysisResult) -> str:
        """生成分析报告"""
        report = []
        report.append("# 代码迁移分析报告")
        report.append("")
        report.append("## 概览")
        report.append(f"- 总文件数: {result.total_files}")
        report.append(f"- 需要迁移的文件数: {len(result.files_to_migrate)}")
        report.append(f"- 需要更新的导入语句: {len(result.imports_to_update)}")
        report.append(f"- 需要转换的方法调用: {len(result.method_calls_to_convert)}")
        report.append(f"- 依赖关系数量: {len(result.dependencies)}")
        report.append(f"- 复杂度分数: {result.complexity_score}/100")
        report.append("")

        if result.potential_issues:
            report.append("## 潜在问题")
            for issue in result.potential_issues:
                report.append(f"- {issue}")
            report.append("")

        report.append("## 迁移顺序")
        for i, file_path in enumerate(result.migration_order, 1):
            report.append(f"{i}. {file_path}")

        return "\n".join(report)
