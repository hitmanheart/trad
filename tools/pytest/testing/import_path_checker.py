#!/usr/bin/env python3
"""Import Path Checker - 导入路径检查机制

检查项目中的导入路径一致性，特别是接口导入路径。
"""

import ast
import os
import sys
from pathlib import Path
from typing import Any


class ImportPathChecker:
    """导入路径检查器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.issues: list[dict[str, Any]] = []

        # 定义接口模块的正确位置
        self.interface_locations = {
            "IUnifiedDataValidationService": "share.interfaces",
            "IDataValidationService": "zservices.interfaces.i_data_orchestrator",
            "ValidationRule": "share.interfaces.i_unified_data_validation_service",
            "ValidationContext": "share.interfaces.i_unified_data_validation_service",
        }

    def check_file(self, file_path: Path) -> list[dict[str, Any]]:
        """检查单个文件的导入路径"""
        issues: list[dict[str, Any]] = []

        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            tree = ast.parse(content)

            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    module = node.module
                    if module:
                        for alias in node.names:
                            name = alias.name
                            if name in self.interface_locations:
                                expected_module = self.interface_locations[name]

                                # 特殊处理：__init__.py文件中的相对导入是正确的
                                if file_path.name == "__init__.py" and module.startswith("."):
                                    continue

                                # 特殊处理：对于share.interfaces.__init__.py中的
                                # IUnifiedDataValidationService
                                # 相对导入 .i_unified_data_validation_service 是正确的
                                if (
                                    file_path.name == "__init__.py"
                                    and "share" + os.sep + "interfaces" in str(file_path)
                                    and name == "IUnifiedDataValidationService"
                                ):
                                    continue

                                if module != expected_module:
                                    issues.append(
                                        {
                                            "file": str(file_path.relative_to(self.project_root)),
                                            "line": node.lineno,
                                            "interface": name,
                                            "current_import": module,
                                            "expected_import": expected_module,
                                            "type": "incorrect_import_path",
                                        }
                                    )

                elif isinstance(node, ast.Import):
                    # 检查直接导入
                    for alias in node.names:
                        name = alias.name
                        # 检查是否有过时的导入路径
                        if "zcore.interfaces.i_unified_data_validation_service" in name:
                            issues.append(
                                {
                                    "file": str(file_path.relative_to(self.project_root)),
                                    "line": node.lineno,
                                    "interface": name,
                                    "current_import": name,
                                    "expected_import": "share.interfaces."
                                    "i_unified_data_validation_service",
                                    "type": "deprecated_import_path",
                                }
                            )

        except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as e:
            issues.append(
                {
                    "file": str(file_path.relative_to(self.project_root)),
                    "line": 0,
                    "error": str(e),
                    "type": "parse_error",
                }
            )

        return issues

    def check_project(self) -> dict[str, Any]:
        """检查整个项目"""
        all_issues: list[dict[str, Any]] = []
        checked_files = 0

        # 检查主要源代码目录
        for directory in ["share", "zcore", "zinfra", "zservices"]:
            dir_path = self.project_root / directory
            if dir_path.exists():
                for py_file in dir_path.rglob("*.py"):
                    if "__pycache__" not in str(py_file):
                        issues = self.check_file(py_file)
                        all_issues.extend(issues)
                        checked_files += 1

        return {
            "checked_files": checked_files,
            "total_issues": len(all_issues),
            "issues": all_issues,
        }

    def generate_report(self, results: dict[str, Any]) -> str:
        """生成检查报告"""
        report = []
        report.append("=" * 60)
        report.append("Import Path Checker Report")
        report.append("=" * 60)
        report.append(f"Checked files: {results['checked_files']}")
        report.append(f"Total issues: {results['total_issues']}")
        report.append("")

        if results["issues"]:
            # 按类型分组
            by_type: dict[str, list[dict[str, Any]]] = {}
            for issue in results["issues"]:
                issue_type = issue["type"]
                if issue_type not in by_type:
                    by_type[issue_type] = []
                by_type[issue_type].append(issue)

            for issue_type, issues in by_type.items():
                report.append(f"## {issue_type.upper()} ({len(issues)} issues)")
                report.append("")

                for issue in issues:
                    if issue_type == "incorrect_import_path":
                        report.append(f"  File: {issue['file']}:{issue['line']}")
                        report.append(f"    Interface: {issue['interface']}")
                        report.append(
                            f"    Current:   from {issue['current_import']} "
                            f"import {issue['interface']}"
                        )
                        report.append(
                            f"    Expected:  from {issue['expected_import']} "
                            f"import {issue['interface']}"
                        )
                        report.append("")
                    elif issue_type == "deprecated_import_path":
                        report.append(f"  File: {issue['file']}:{issue['line']}")
                        report.append(f"    Deprecated: {issue['current_import']}")
                        report.append(f"    Use instead: {issue['expected_import']}")
                        report.append("")
                    elif issue_type == "parse_error":
                        report.append(f"  File: {issue['file']}")
                        report.append(f"    Error: {issue['error']}")
                        report.append("")
        else:
            report.append("✓ No import path issues found!")

        report.append("=" * 60)
        return "\n".join(report)


def main() -> None:
    """主函数"""
    if len(sys.argv) > 1:
        project_root = sys.argv[1]
    else:
        project_root = os.getcwd()

    checker = ImportPathChecker(project_root)
    results = checker.check_project()
    report = checker.generate_report(results)

    print(report)

    # 如果有问题，返回非零退出码
    if results["total_issues"] > 0:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
