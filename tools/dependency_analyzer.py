#!/usr/bin/env python3
"""Module dependency analysis tool
Analyze module import relationships in the project and find circular dependencies
"""

import ast
import os
import sys
from collections import defaultdict
from pathlib import Path


class DependencyAnalyzer:
    """Module dependency analyzer"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.dependencies: dict[str, set[str]] = defaultdict(set)
        self.reverse_dependencies: dict[str, set[str]] = defaultdict(set)
        self.modules: set[str] = set()

    def analyze_file(self, file_path: Path) -> list[str]:
        """Analyze import dependencies of a Python file"""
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
        except (OSError, SyntaxError, UnicodeDecodeError, ValueError) as e:
            print(f"Error analyzing {file_path}: {e}")
            return []

    def get_module_name(self, file_path: Path) -> str:
        """Get the module name corresponding to the file"""
        relative_path = file_path.relative_to(self.project_root)

        # Remove .py suffix
        if relative_path.suffix == ".py":
            relative_path = relative_path.with_suffix("")

        # Convert path to module name
        module_parts = list(relative_path.parts)

        # Remove __init__.py to make it a module name
        if module_parts[-1] == "__init__":
            module_parts = module_parts[:-1]

        return ".".join(module_parts)

    def is_internal_module(self, module_name: str) -> bool:
        """Check if it's an internal project module"""
        # Prefixes for internal modules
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

    def scan_project(self) -> None:
        """Scan the entire project's dependencies"""
        print(f"Scanning project: {self.project_root}")

        # Find all Python files
        python_files = []
        for root, dirs, files in os.walk(self.project_root):
            # Skip hidden directories
            dirs[:] = [
                d for d in dirs if not d.startswith(".") and d not in ["__pycache__", "venv", "env"]
            ]

            for file in files:
                if file.endswith(".py"):
                    python_files.append(Path(root) / file)

        print(f"Found {len(python_files)} Python files")

        # Analyze each file
        for file_path in python_files:
            module_name = self.get_module_name(file_path)
            self.modules.add(module_name)

            imports = self.analyze_file(file_path)

            for import_name in imports:
                # Register internal modules
                if self.is_internal_module(import_name):
                    self.dependencies[module_name].add(import_name)
                    self.reverse_dependencies[import_name].add(module_name)

    def find_cycles(self) -> list[list[str]]:
        """Find circular dependencies using DFS"""
        visited = set()
        rec_stack = set()
        cycles = []

        def dfs(node: str, path: list[str]) -> bool:
            if node in rec_stack:
                # Found circular dependency, record the cycle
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
                if neighbor in self.modules:  # Only consider internal modules
                    dfs(neighbor, path)

            rec_stack.remove(node)
            path.pop()
            return False

        for module in self.modules:
            if module not in visited:
                dfs(module, [])

        return cycles

    def get_dependency_stats(self) -> dict[str, int]:
        """Get dependency statistics"""
        stats = {
            "total_modules": len(self.modules),
            "total_dependencies": sum(len(deps) for deps in self.dependencies.values()),
            "modules_with_dependencies": len([m for m in self.modules if self.dependencies[m]]),
            "max_dependencies": max((len(deps) for deps in self.dependencies.values()), default=0),
        }

        return stats

    def get_top_dependent_modules(self, top_n: int = 10) -> list[tuple[str, int]]:
        """Get modules with the most dependencies"""
        module_dep_counts = [(module, len(deps)) for module, deps in self.dependencies.items()]
        module_dep_counts.sort(key=lambda x: x[1], reverse=True)
        return module_dep_counts[:top_n]

    def get_top_depended_modules(self, top_n: int = 10) -> list[tuple[str, int]]:
        """Get modules that are depended on the most"""
        module_rdep_counts = [
            (module, len(deps)) for module, deps in self.reverse_dependencies.items()
        ]
        module_rdep_counts.sort(key=lambda x: x[1], reverse=True)
        return module_rdep_counts[:top_n]

    def print_analysis_report(self) -> bool:
        """Print analysis report"""
        print("\n" + "=" * 60)
        print("Module Dependency Analysis Report")
        print("=" * 60)

        # Basic statistics
        stats = self.get_dependency_stats()
        print("\n📊 Basic Statistics:")
        print(f"  Total modules: {stats['total_modules']}")
        print(f"  Total dependencies: {stats['total_dependencies']}")
        print(f"  Modules with dependencies: {stats['modules_with_dependencies']}")
        print(f"  Maximum dependencies: {stats['max_dependencies']}")

        # Circular dependency check
        cycles = self.find_cycles()
        print("\n🔄 Circular Dependency Check:")
        if cycles:
            print(f"  Found {len(cycles)} circular dependencies:")
            for i, cycle in enumerate(cycles, 1):
                print(f"    {i}. {' -> '.join(cycle)}")
        else:
            print("  ✅ No circular dependencies found")

        # Modules with the most dependencies
        print("\n📈 Modules with Most Dependencies (Top 10):")
        top_dependent = self.get_top_dependent_modules(10)
        for module, count in top_dependent:
            if count > 0:
                print(f"  {module}: {count} dependencies")

        # Modules that are depended on the most
        print("\n📉 Most Depended Modules (Top 10):")
        top_depended = self.get_top_depended_modules(10)
        for module, count in top_depended:
            if count > 0:
                print(f"  {module}: depended by {count} modules")

        print("\n" + "=" * 60)

        return len(cycles) == 0


def analyze_dependencies(project_root: str) -> bool:
    """Main function to analyze project dependencies"""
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
