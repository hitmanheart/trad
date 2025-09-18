"""异常处理覆盖率检查工具

分析项目中的异常处理模式，识别：
1. 未使用统一异常处理装饰器的函数
2. 原始try-catch块的使用情况
3. 异常处理覆盖率统计
4. 重构建议生成
"""

import ast
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ExceptionPattern:
    """异常处理模式"""

    file_path: str
    line_number: int
    pattern_type: str  # 'try_catch', 'decorator', 'raise'
    function_name: str | None = None
    exception_types: list[str] = None
    has_logging: bool = False
    has_audit: bool = False
    decorator_type: str | None = None


class ExceptionPatternVisitor(ast.NodeVisitor):
    """AST访问器，用于分析异常处理模式"""

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.patterns: list[ExceptionPattern] = []
        self.current_function: str | None = None
        self.exception_decorators = {
            "exception_handler",
            "data_exception_handler",
            "cache_exception_handler",
            "api_exception_handler",
            "ui_exception_handler",
            "service_exception_handler",
            "strategy_exception_handler",
        }

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """访问函数定义"""
        old_function = self.current_function
        self.current_function = node.name

        # 检查装饰器
        for decorator in node.decorator_list:
            decorator_name = self._get_decorator_name(decorator)
            if decorator_name in self.exception_decorators:
                pattern = ExceptionPattern(
                    file_path=self.file_path,
                    line_number=node.lineno,
                    pattern_type="decorator",
                    function_name=node.name,
                    decorator_type=decorator_name,
                )
                self.patterns.append(pattern)

        self.generic_visit(node)
        self.current_function = old_function

    def visit_Try(self, node: ast.Try) -> None:
        """访问try语句"""
        exception_types = []
        has_logging = False
        has_audit = False

        # 分析except子句
        for handler in node.handlers:
            if handler.type:
                exception_types.append(self._get_exception_type(handler.type))

            # 检查是否有日志记录
            for stmt in handler.body:
                if self._has_logging_call(stmt):
                    has_logging = True
                if self._has_audit_call(stmt):
                    has_audit = True

        pattern = ExceptionPattern(
            file_path=self.file_path,
            line_number=node.lineno,
            pattern_type="try_catch",
            function_name=self.current_function,
            exception_types=exception_types,
            has_logging=has_logging,
            has_audit=has_audit,
        )
        self.patterns.append(pattern)

        self.generic_visit(node)

    def visit_Raise(self, node: ast.Raise) -> None:
        """访问raise语句"""
        exception_type = None
        if node.exc:
            exception_type = self._get_exception_type(node.exc)

        pattern = ExceptionPattern(
            file_path=self.file_path,
            line_number=node.lineno,
            pattern_type="raise",
            function_name=self.current_function,
            exception_types=[exception_type] if exception_type else [],
        )
        self.patterns.append(pattern)

        self.generic_visit(node)

    def _get_decorator_name(self, decorator: ast.AST) -> str:
        """获取装饰器名称"""
        if isinstance(decorator, ast.Name):
            return decorator.id
        elif isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name):
            return decorator.func.id
        return "unknown"

    def _get_exception_type(self, node: ast.AST) -> str:
        """获取异常类型名称"""
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            return f"{self._get_exception_type(node.value)}.{node.attr}"
        elif isinstance(node, ast.Call):
            return self._get_exception_type(node.func)
        return "unknown"

    def _has_logging_call(self, node: ast.AST) -> bool:
        """检查是否包含日志调用"""
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Attribute):
                if func.attr in ["debug", "info", "warning", "error", "critical"]:
                    return True
                if isinstance(func.value, ast.Name) and "log" in func.value.id.lower():
                    return True
        return False

    def _has_audit_call(self, node: ast.AST) -> bool:
        """检查是否包含审计调用"""
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Attribute):
                if isinstance(func.value, ast.Name) and "audit" in func.value.id.lower():
                    return True
        return False


class ExceptionCoverageChecker:
    """异常处理覆盖率检查器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.patterns: list[ExceptionPattern] = []
        self.exclude_dirs = {".git", "__pycache__", ".pytest_cache", "node_modules", ".trae"}
        self.exclude_files = {"conftest.py"}

    def analyze_project(self) -> dict[str, any]:
        """分析整个项目的异常处理覆盖率"""
        self.patterns = []

        # 遍历所有Python文件
        for py_file in self._find_python_files():
            try:
                self._analyze_file(py_file)
            except Exception as e:
                print(f"分析文件 {py_file} 时出错: {e}")

        return self._generate_report()

    def _find_python_files(self) -> list[Path]:
        """查找所有Python文件"""
        python_files = []

        for root, dirs, files in os.walk(self.project_root):
            # 排除特定目录
            dirs[:] = [d for d in dirs if d not in self.exclude_dirs]

            for file in files:
                if file.endswith(".py") and file not in self.exclude_files:
                    python_files.append(Path(root) / file)

        return python_files

    def _analyze_file(self, file_path: Path) -> None:
        """分析单个文件"""
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            tree = ast.parse(content)
            visitor = ExceptionPatternVisitor(str(file_path))
            visitor.visit(tree)

            self.patterns.extend(visitor.patterns)

        except SyntaxError as e:
            print(f"语法错误在文件 {file_path}: {e}")
        except UnicodeDecodeError:
            # 尝试其他编码
            try:
                with open(file_path, encoding="gbk") as f:
                    content = f.read()
                tree = ast.parse(content)
                visitor = ExceptionPatternVisitor(str(file_path))
                visitor.visit(tree)
                self.patterns.extend(visitor.patterns)
            except Exception as e:
                print(f"无法读取文件 {file_path}: {e}")

    def _generate_report(self) -> dict[str, any]:
        """生成分析报告"""
        # 按文件分组
        files_analysis = {}
        decorator_count = 0
        try_catch_count = 0
        unhandled_try_catch = []

        for pattern in self.patterns:
            file_path = pattern.file_path
            if file_path not in files_analysis:
                files_analysis[file_path] = {
                    "decorators": [],
                    "try_catches": [],
                    "raises": [],
                }

            if pattern.pattern_type == "decorator":
                files_analysis[file_path]["decorators"].append(pattern)
                decorator_count += 1
            elif pattern.pattern_type == "try_catch":
                files_analysis[file_path]["try_catches"].append(pattern)
                try_catch_count += 1

                # 检查是否为未处理的try-catch（没有日志和审计）
                if not pattern.has_logging and not pattern.has_audit:
                    unhandled_try_catch.append(pattern)
            elif pattern.pattern_type == "raise":
                files_analysis[file_path]["raises"].append(pattern)

        # 计算覆盖率
        total_exception_handling = decorator_count + try_catch_count
        coverage_rate = (
            (decorator_count / total_exception_handling * 100)
            if total_exception_handling > 0
            else 0
        )

        # 生成重构建议
        refactor_suggestions = self._generate_refactor_suggestions(unhandled_try_catch)

        return {
            "summary": {
                "total_files": len(files_analysis),
                "decorator_usage": decorator_count,
                "try_catch_usage": try_catch_count,
                "coverage_rate": round(coverage_rate, 2),
                "unhandled_try_catch": len(unhandled_try_catch),
            },
            "files_analysis": files_analysis,
            "unhandled_patterns": unhandled_try_catch,
            "refactor_suggestions": refactor_suggestions,
        }

    def _generate_refactor_suggestions(
        self, unhandled_patterns: list[ExceptionPattern]
    ) -> list[dict[str, str]]:
        """生成重构建议"""
        suggestions = []

        for pattern in unhandled_patterns:
            suggestion = {
                "file": pattern.file_path,
                "line": pattern.line_number,
                "function": pattern.function_name or "unknown",
                "current_pattern": "try-catch without logging/audit",
                "suggested_improvement": self._suggest_decorator(pattern),
                "reason": "建议使用统一的异常处理装饰器，提供标准化的日志记录和审计功能",
            }
            suggestions.append(suggestion)

        return suggestions

    def _suggest_decorator(self, pattern: ExceptionPattern) -> str:
        """根据文件路径和异常类型建议合适的装饰器"""
        file_path = pattern.file_path.lower()

        if "data" in file_path or "cache" in file_path:
            return (
                '@data_exception_handler("operation_name", '
                "strategy=ExceptionHandlingStrategy.FALLBACK)"
            )
        elif "api" in file_path or "service" in file_path:
            return '@api_exception_handler("operation_name", max_retries=3)'
        elif "ui" in file_path or "page" in file_path:
            return '@ui_exception_handler("operation_name", fallback_value=None)'
        elif "strategy" in file_path:
            return '@strategy_exception_handler("operation_name")'
        else:
            return '@exception_handler("operation_name", "module_name")'

    def print_summary(self, report: dict[str, any]) -> None:
        """打印分析摘要"""
        summary = report["summary"]

        print("\n=== 异常处理覆盖率分析报告 ===")
        print(f"分析文件数: {summary['total_files']}")
        print(f"使用装饰器的异常处理: {summary['decorator_usage']}")
        print(f"原始try-catch块: {summary['try_catch_usage']}")
        print(f"覆盖率: {summary['coverage_rate']}%")
        print(f"未规范处理的try-catch: {summary['unhandled_try_catch']}")

        if report["refactor_suggestions"]:
            print("\n=== 重构建议 ===")
            for i, suggestion in enumerate(report["refactor_suggestions"][:10], 1):  # 只显示前10个
                print(f"{i}. {suggestion['file']}:{suggestion['line']}")
                print(f"   函数: {suggestion['function']}")
                print(f"   建议: {suggestion['suggested_improvement']}")
                print(f"   原因: {suggestion['reason']}")
                print()

    def export_report(self, report: dict[str, any], output_file: str) -> None:
        """导出分析报告到文件"""
        import json

        # 转换ExceptionPattern对象为字典
        serializable_report = self._make_serializable(report)

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(serializable_report, f, ensure_ascii=False, indent=2)

        print(f"报告已导出到: {output_file}")

    def _make_serializable(self, obj) -> any:
        """将对象转换为可序列化的格式"""
        if isinstance(obj, ExceptionPattern):
            return {
                "file_path": obj.file_path,
                "line_number": obj.line_number,
                "pattern_type": obj.pattern_type,
                "function_name": obj.function_name,
                "exception_types": obj.exception_types,
                "has_logging": obj.has_logging,
                "has_audit": obj.has_audit,
                "decorator_type": obj.decorator_type,
            }
        elif isinstance(obj, dict):
            return {k: self._make_serializable(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._make_serializable(item) for item in obj]
        else:
            return obj


def main():
    """主函数，用于命令行执行"""
    import argparse

    parser = argparse.ArgumentParser(description="异常处理覆盖率检查工具")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--output", help="输出报告文件路径")
    parser.add_argument("--summary-only", action="store_true", help="只显示摘要")

    args = parser.parse_args()

    checker = ExceptionCoverageChecker(args.project_root)
    report = checker.analyze_project()

    checker.print_summary(report)

    if args.output:
        checker.export_report(report, args.output)

    if not args.summary_only and report["refactor_suggestions"]:
        print(f"\n发现 {len(report['refactor_suggestions'])} 个可优化的异常处理模式")
        print("建议使用统一的异常处理装饰器来提高代码质量和可维护性")


if __name__ == "__main__":
    main()
