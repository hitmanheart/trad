#!/usr/bin/env python3
"""
模块依赖关系分析工具
分析项目中的模块导入关系，识别循环依赖
"""

import ast
import os
import sys
from collections import defaultdict
from pathlib import Path


class DependencyAnalyzer:
    """模块依赖关系分析器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.dependencies: dict[str, set[str]] = defaultdict(set)
        self.reverse_dependencies: dict[str, set[str]] = defaultdict(set)
        self.modules: set[str] = set()

    def analyze_file(self, file_path: Path) -> list[str]:
        """分析单个Python文件的导入依赖"""
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            tree = ast.parse(content)
            imports = []

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.append(node.module)

            return imports
        except Exception as e:
            print(f"Error analyzing {file_path}: {e}")
            return []

    def get_module_name(self, file_path: Path) -> str:
        """获取文件对应的模块名"""
        relative_path = file_path.relative_to(self.project_root)

        # 移除.py扩展名
        if relative_path.suffix == ".py":
            relative_path = relative_path.with_suffix("")

        # 将路径转换为模块名
        module_parts = list(relative_path.parts)

        # 如果是__init__.py，使用父目录名
        if module_parts[-1] == "__init__":
            module_parts = module_parts[:-1]

        return ".".join(module_parts)

    def is_internal_module(self, module_name: str) -> bool:
        """判断是否为项目内部模块"""
        # 检查是否为相对导入或项目内模块
        internal_prefixes = [
            "core",
            "ui",
            "trad_data",
            "strategies",
            "news",
            "config",
            "services",
            "utils",
            "backtest",
            "traders",
            "tools",
        ]

        return any(module_name.startswith(prefix) for prefix in internal_prefixes)

    def scan_project(self):
        """扫描整个项目的依赖关系"""
        print(f"Scanning project: {self.project_root}")

        # 收集所有Python文件
        python_files = []
        for root, dirs, files in os.walk(self.project_root):
            # 跳过一些目录
            dirs[:] = [
                d for d in dirs if not d.startswith(".") and d not in ["__pycache__", "venv", "env"]
            ]

            for file in files:
                if file.endswith(".py"):
                    python_files.append(Path(root) / file)

        print(f"Found {len(python_files)} Python files")

        # 分析每个文件的依赖
        for file_path in python_files:
            module_name = self.get_module_name(file_path)
            self.modules.add(module_name)

            imports = self.analyze_file(file_path)

            for import_name in imports:
                # 只关注内部模块
                if self.is_internal_module(import_name):
                    self.dependencies[module_name].add(import_name)
                    self.reverse_dependencies[import_name].add(module_name)

    def find_cycles(self) -> list[list[str]]:
        """使用DFS查找循环依赖"""
        visited = set()
        rec_stack = set()
        cycles = []

        def dfs(node: str, path: list[str]) -> bool:
            if node in rec_stack:
                # 找到循环，提取循环部分
                cycle_start = path.index(node)
                cycle = path[cycle_start:] + [node]
                cycles.append(cycle)
                return True

            if node in visited:
                return False

            visited.add(node)
            rec_stack.add(node)
            path.append(node)

            for neighbor in self.dependencies.get(node, set()):
                if neighbor in self.modules:  # 只考虑项目内模块
                    dfs(neighbor, path)

            rec_stack.remove(node)
            path.pop()
            return False

        for module in self.modules:
            if module not in visited:
                dfs(module, [])

        return cycles

    def get_dependency_stats(self) -> dict[str, int]:
        """获取依赖统计信息"""
        stats = {
            "total_modules": len(self.modules),
            "total_dependencies": sum(len(deps) for deps in self.dependencies.values()),
            "modules_with_dependencies": len([m for m in self.modules if self.dependencies[m]]),
            "max_dependencies": max((len(deps) for deps in self.dependencies.values()), default=0),
        }

        return stats

    def get_top_dependent_modules(self, top_n: int = 10) -> list[tuple[str, int]]:
        """获取依赖最多的模块"""
        module_dep_counts = [(module, len(deps)) for module, deps in self.dependencies.items()]
        module_dep_counts.sort(key=lambda x: x[1], reverse=True)
        return module_dep_counts[:top_n]

    def get_top_depended_modules(self, top_n: int = 10) -> list[tuple[str, int]]:
        """获取被依赖最多的模块"""
        module_rdep_counts = [
            (module, len(deps)) for module, deps in self.reverse_dependencies.items()
        ]
        module_rdep_counts.sort(key=lambda x: x[1], reverse=True)
        return module_rdep_counts[:top_n]

    def print_analysis_report(self):
        """打印分析报告"""
        print("\n" + "=" * 60)
        print("模块依赖关系分析报告")
        print("=" * 60)

        # 基本统计
        stats = self.get_dependency_stats()
        print("\n📊 基本统计:")
        print(f"  总模块数: {stats['total_modules']}")
        print(f"  总依赖数: {stats['total_dependencies']}")
        print(f"  有依赖的模块数: {stats['modules_with_dependencies']}")
        print(f"  最大依赖数: {stats['max_dependencies']}")

        # 循环依赖检查
        cycles = self.find_cycles()
        print("\n🔄 循环依赖检查:")
        if cycles:
            print(f"  发现 {len(cycles)} 个循环依赖:")
            for i, cycle in enumerate(cycles, 1):
                print(f"    {i}. {' -> '.join(cycle)}")
        else:
            print("  ✅ 未发现循环依赖")

        # 依赖最多的模块
        print("\n📈 依赖最多的模块 (Top 10):")
        top_dependent = self.get_top_dependent_modules(10)
        for module, count in top_dependent:
            if count > 0:
                print(f"  {module}: {count} 个依赖")

        # 被依赖最多的模块
        print("\n🎯 被依赖最多的模块 (Top 10):")
        top_depended = self.get_top_depended_modules(10)
        for module, count in top_depended:
            if count > 0:
                print(f"  {module}: 被 {count} 个模块依赖")

        print("\n" + "=" * 60)

        return len(cycles) == 0


def analyze_dependencies(project_root: str) -> bool:
    """分析项目依赖关系的主函数"""
    analyzer = DependencyAnalyzer(project_root)
    analyzer.scan_project()
    return analyzer.print_analysis_report()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        project_path = sys.argv[1]
    else:
        project_path = os.getcwd()

    success = analyze_dependencies(project_path)
    sys.exit(0 if success else 1)
