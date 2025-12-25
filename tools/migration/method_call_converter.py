"""方法调用转换工具

自动转换代码中的方法调用，将旧接口的方法调用转换为新统一接口的方法调用。

主要功能：
1. 检测需要转换的方法调用
2. 应用转换规则
3. 更新方法调用语法
4. 处理参数映射
5. 验证转换结果
"""

import ast
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .code_analyzer import MethodCallInfo

logger = logging.getLogger(__name__)


@dataclass
class MethodMapping:
    """方法映射规则"""

    old_method: str
    new_method: str
    parameter_mappings: dict[str, str] = None  # 参数名映射
    parameter_transformations: dict[str, Callable] = None  # 参数值转换
    return_value_transformation: Callable | None = None  # 返回值转换
    requires_context: bool = False  # 是否需要上下文信息
    deprecation_warning: str | None = None  # 弃用警告


@dataclass
class ConversionResult:
    """转换结果"""

    file_path: str
    success: bool
    conversions_made: int
    old_calls: list[str]
    new_calls: list[str]
    error_message: str | None = None
    warnings: list[str] = None


class MethodCallConverter:
    """方法调用转换器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.method_mappings = self._create_method_mappings()
        self.dry_run = False

    def _create_method_mappings(self) -> dict[str, dict[str, MethodMapping]]:
        """创建方法映射规则"""
        mappings = {
            # IDataManager 方法映射
            "IDataManager": {
                "get_data": MethodMapping(
                    old_method="get_data",
                    new_method="get_data",
                    parameter_mappings={
                        "symbol": "symbol",
                        "start_date": "start_date",
                        "end_date": "end_date",
                        "data_type": "data_type",
                    },
                ),
                "save_data": MethodMapping(
                    old_method="save_data",
                    new_method="save_data",
                    parameter_mappings={
                        "symbol": "symbol",
                        "data": "data",
                        "data_type": "data_type",
                    },
                ),
                "delete_data": MethodMapping(
                    old_method="delete_data",
                    new_method="delete_data",
                    parameter_mappings={
                        "symbol": "symbol",
                        "data_type": "data_type",
                    },
                ),
                "get_available_symbols": MethodMapping(
                    old_method="get_available_symbols",
                    new_method="get_available_data",
                    parameter_mappings={
                        "data_type": "data_type",
                    },
                    return_value_transformation=lambda x: (
                        x.get("symbols", []) if isinstance(x, dict) else x
                    ),
                ),
            },
            # ICacheManager 方法映射
            "ICacheManager": {
                "get": MethodMapping(
                    old_method="get",
                    new_method="get",
                    parameter_mappings={
                        "key": "key",
                        "default": "default",
                    },
                ),
                "set": MethodMapping(
                    old_method="set",
                    new_method="set",
                    parameter_mappings={
                        "key": "key",
                        "value": "value",
                        "ttl": "ttl",
                    },
                ),
                "delete": MethodMapping(
                    old_method="delete",
                    new_method="delete",
                    parameter_mappings={
                        "key": "key",
                    },
                ),
                "exists": MethodMapping(
                    old_method="exists",
                    new_method="exists",
                    parameter_mappings={
                        "key": "key",
                    },
                ),
                "clear": MethodMapping(
                    old_method="clear",
                    new_method="clear_all",
                    parameter_mappings={},
                ),
                "get_stats": MethodMapping(
                    old_method="get_stats",
                    new_method="get_cache_stats",
                    parameter_mappings={},
                ),
            },
            # IServiceRegistry 方法映射
            "IServiceRegistry": {
                "register_service": MethodMapping(
                    old_method="register_service",
                    new_method="register_service",
                    parameter_mappings={
                        "service_name": "service_name",
                        "service_instance": "service_instance",
                        "singleton": "singleton",
                    },
                ),
                "get_service": MethodMapping(
                    old_method="get_service",
                    new_method="get_service",
                    parameter_mappings={
                        "service_name": "service_name",
                    },
                ),
                "list_services": MethodMapping(
                    old_method="list_services",
                    new_method="list_services",
                    parameter_mappings={},
                ),
                "unregister_service": MethodMapping(
                    old_method="unregister_service",
                    new_method="unregister_service",
                    parameter_mappings={
                        "service_name": "service_name",
                    },
                ),
                "service_exists": MethodMapping(
                    old_method="service_exists",
                    new_method="has_service",
                    parameter_mappings={
                        "service_name": "service_name",
                    },
                ),
            },
            # IConfigManager 方法映射
            "IConfigManager": {
                "get_config": MethodMapping(
                    old_method="get_config",
                    new_method="get_config",
                    parameter_mappings={
                        "key": "key",
                        "default": "default",
                    },
                ),
                "set_config": MethodMapping(
                    old_method="set_config",
                    new_method="set_config",
                    parameter_mappings={
                        "key": "key",
                        "value": "value",
                    },
                ),
                "reload_config": MethodMapping(
                    old_method="reload_config",
                    new_method="reload_config",
                    parameter_mappings={},
                ),
                "get_all_config": MethodMapping(
                    old_method="get_all_config",
                    new_method="get_all_configs",
                    parameter_mappings={},
                ),
                "config_exists": MethodMapping(
                    old_method="config_exists",
                    new_method="has_config",
                    parameter_mappings={
                        "key": "key",
                    },
                ),
            },
        }

        return mappings

    def convert_method_calls_in_file(self, file_path: str) -> ConversionResult:
        """转换单个文件中的方法调用"""
        file_path = Path(file_path)

        try:
            # 读取文件内容
            with open(file_path, encoding="utf-8") as f:
                original_content = f.read()

            # 解析AST
            tree = ast.parse(original_content, filename=str(file_path))

            # 查找需要转换的方法调用
            method_calls = self._find_method_calls(tree, str(file_path), original_content)

            if not method_calls:
                return ConversionResult(
                    file_path=str(file_path),
                    success=True,
                    conversions_made=0,
                    old_calls=[],
                    new_calls=[],
                    error_message="无需转换方法调用",
                )

            # 转换内容
            converted_content, old_calls, new_calls, warnings = self._convert_content(
                original_content,
                method_calls,
            )

            # 验证语法
            try:
                ast.parse(converted_content, filename=str(file_path))
            except SyntaxError as e:
                return ConversionResult(
                    file_path=str(file_path),
                    success=False,
                    conversions_made=0,
                    old_calls=old_calls,
                    new_calls=new_calls,
                    error_message=f"语法错误: {e}",
                    warnings=warnings,
                )

            # 写入转换后的内容
            if not self.dry_run:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(converted_content)

            return ConversionResult(
                file_path=str(file_path),
                success=True,
                conversions_made=len(old_calls),
                old_calls=old_calls,
                new_calls=new_calls,
                warnings=warnings,
            )

        except Exception as e:
            logger.error(f"转换文件 {file_path} 时出错: {e}")
            return ConversionResult(
                file_path=str(file_path),
                success=False,
                conversions_made=0,
                old_calls=[],
                new_calls=[],
                error_message=str(e),
            )

    def _find_method_calls(
        self,
        tree: ast.AST,
        file_path: str,
        content: str,
    ) -> list[MethodCallInfo]:
        """查找需要转换的方法调用"""
        method_calls = []
        lines = content.split("\n")

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                object_name = self._get_object_name(node.func.value)
                method_name = node.func.attr

                # 检查是否需要转换
                if self._needs_conversion(object_name, method_name):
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

    def _get_object_name(self, node: ast.AST) -> str:
        """获取对象名称"""
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return f"{self._get_object_name(node.value)}.{node.attr}"
        return "unknown"

    def _needs_conversion(self, object_name: str, method_name: str) -> bool:
        """检查是否需要转换"""
        # 检查是否是目标接口的方法
        for _interface_name, methods in self.method_mappings.items():
            if method_name in methods:
                # 简化的检查，实际应该更精确地识别对象类型
                return True
        return False

    def _convert_content(
        self,
        content: str,
        method_calls: list[MethodCallInfo],
    ) -> tuple[str, list[str], list[str], list[str]]:
        """转换文件内容中的方法调用"""
        lines = content.split("\n")
        old_calls = []
        new_calls = []
        warnings = []

        # 按行号倒序处理，避免行号变化影响
        calls_by_line = {}
        for call_info in method_calls:
            if call_info.line_number not in calls_by_line:
                calls_by_line[call_info.line_number] = []
            calls_by_line[call_info.line_number].append(call_info)

        # 处理每一行的方法调用
        for line_num in sorted(calls_by_line.keys(), reverse=True):
            line_calls = calls_by_line[line_num]
            line_index = line_num - 1  # 转换为0基索引

            if line_index < len(lines):
                old_line = lines[line_index]
                new_line, line_warnings = self._transform_method_calls_in_line(old_line, line_calls)

                if new_line != old_line:
                    old_calls.append(old_line.strip())
                    new_calls.append(new_line.strip())
                    lines[line_index] = new_line
                    warnings.extend(line_warnings)

        return "\n".join(lines), old_calls, new_calls, warnings

    def _transform_method_calls_in_line(
        self,
        line: str,
        calls: list[MethodCallInfo],
    ) -> tuple[str, list[str]]:
        """转换单行中的方法调用"""
        transformed_line = line
        warnings = []

        for call_info in calls:
            mapping = self._find_method_mapping(call_info.method_name)
            if mapping:
                # 替换方法名
                if mapping.old_method != mapping.new_method:
                    # 使用正则表达式精确替换方法名
                    pattern = rf"\.{re.escape(mapping.old_method)}\s*\("
                    replacement = f".{mapping.new_method}("
                    transformed_line = re.sub(pattern, replacement, transformed_line)

                # 处理参数映射（简化实现）
                if mapping.parameter_mappings:
                    transformed_line, param_warnings = self._transform_parameters(
                        transformed_line,
                        mapping.parameter_mappings,
                    )
                    warnings.extend(param_warnings)

                # 添加弃用警告
                if mapping.deprecation_warning:
                    warnings.append(f"行 {call_info.line_number}: {mapping.deprecation_warning}")

        return transformed_line, warnings

    def _find_method_mapping(self, method_name: str) -> MethodMapping | None:
        """查找方法映射规则"""
        for _interface_name, methods in self.method_mappings.items():
            if method_name in methods:
                return methods[method_name]
        return None

    def _transform_parameters(
        self,
        line: str,
        parameter_mappings: dict[str, str],
    ) -> tuple[str, list[str]]:
        """转换参数（简化实现）"""
        warnings = []
        transformed_line = line

        # 这里应该实现更复杂的参数转换逻辑
        # 目前只是简单的字符串替换
        for old_param, new_param in parameter_mappings.items():
            if old_param != new_param:
                # 使用正则表达式替换参数名
                pattern = rf"\b{re.escape(old_param)}\s*="
                replacement = f"{new_param}="
                if re.search(pattern, transformed_line):
                    transformed_line = re.sub(pattern, replacement, transformed_line)
                    warnings.append(f"参数名已从 '{old_param}' 更改为 '{new_param}'")

        return transformed_line, warnings

    def convert_method_calls_in_directory(
        self,
        directory: str,
        exclude_patterns: list[str] | None = None,
    ) -> list[ConversionResult]:
        """转换目录中所有文件的方法调用"""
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

        # 转换每个文件
        for file_path in python_files:
            result = self.convert_method_calls_in_file(str(file_path))
            results.append(result)

            if result.success and result.conversions_made > 0:
                logger.info(f"已转换文件: {file_path} ({result.conversions_made} 个调用)")
            elif not result.success:
                logger.error(f"转换失败: {file_path} - {result.error_message}")

        return results

    def set_dry_run(self, dry_run: bool):
        """设置试运行模式"""
        self.dry_run = dry_run

    def generate_conversion_report(self, results: list[ConversionResult]) -> str:
        """生成转换报告"""
        report = []
        report.append("# 方法调用转换报告")
        report.append("")

        # 统计信息
        total_files = len(results)
        successful_conversions = len([r for r in results if r.success and r.conversions_made > 0])
        failed_conversions = len([r for r in results if not r.success])
        no_changes = len([r for r in results if r.success and r.conversions_made == 0])
        total_conversions = sum(r.conversions_made for r in results if r.success)

        report.append("## 统计信息")
        report.append(f"- 总文件数: {total_files}")
        report.append(f"- 成功转换: {successful_conversions}")
        report.append(f"- 转换失败: {failed_conversions}")
        report.append(f"- 无需转换: {no_changes}")
        report.append(f"- 总转换数: {total_conversions}")
        report.append("")

        # 成功转换的文件
        if successful_conversions > 0:
            report.append("## 成功转换的文件")
            for result in results:
                if result.success and result.conversions_made > 0:
                    report.append(f"### {result.file_path}")
                    report.append(f"**转换数量:** {result.conversions_made}")

                    if result.old_calls and result.new_calls:
                        report.append("**转换示例:**")
                        for old_call, new_call in zip(
                            result.old_calls[:3],
                            result.new_calls[:3],
                            strict=False,
                        ):  # 只显示前3个
                            report.append(f"- 旧: `{old_call}`")
                            report.append(f"- 新: `{new_call}`")

                    if result.warnings:
                        report.append("**警告:**")
                        for warning in result.warnings:
                            report.append(f"- {warning}")

                    report.append("")

        # 失败的文件
        if failed_conversions > 0:
            report.append("## 转换失败的文件")
            for result in results:
                if not result.success:
                    report.append(f"### {result.file_path}")
                    report.append(f"**错误信息:** {result.error_message}")
                    if result.warnings:
                        report.append("**警告:**")
                        for warning in result.warnings:
                            report.append(f"- {warning}")
                    report.append("")

        return "\n".join(report)

    def validate_conversions(self, results: list[ConversionResult]) -> dict[str, list[str]]:
        """验证转换结果"""
        validation_results = {
            "syntax_errors": [],
            "runtime_errors": [],
            "warnings": [],
        }

        for result in results:
            if result.success and result.conversions_made > 0:
                try:
                    # 检查语法
                    with open(result.file_path, encoding="utf-8") as f:
                        content = f.read()

                    ast.parse(content, filename=result.file_path)

                    # 收集警告
                    if result.warnings:
                        validation_results["warnings"].extend(
                            [f"{result.file_path}: {warning}" for warning in result.warnings]
                        )

                except SyntaxError as e:
                    validation_results["syntax_errors"].append(f"{result.file_path}: {e}")
                except Exception as e:
                    validation_results["runtime_errors"].append(f"{result.file_path}: {e}")

        return validation_results
