#!/usr/bin/env python3
"""
循环依赖深度分析工具

基于docs/architecture/PROJECT_CONTRACTS.md的五层架构规范，
深度分析项目中的循环依赖问题，特别是工厂文件相关的依赖关系。
"""

import ast
import os
from collections import defaultdict
from pathlib import Path


class CircularDependencyAnalyzer:
    """循环依赖分析器"""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.dependencies: dict[str, set[str]] = defaultdict(set)
        self.factory_files: set[str] = set()
        self.layer_violations: list[tuple[str, str, str]] = []

        # 五层架构依赖规则
        self.layer_hierarchy = {
            "zui": 0,  # UI层
            "zapi": 1,  # API层
            "zservices": 2,  # 服务层
            "zcore": 3,  # 核心层
            "zinfra": 4,  # 基础设施层
            "trad_data": 5,  # 数据层
            "share": 6,  # 共享层
            "strategies": 2,  # 策略层（等同服务层）
            "tests": 7,  # 测试层（可依赖任何层）
            "scripts": 7,  # 脚本层（可依赖任何层）
            "tools": 7,  # 工具层（可依赖任何层）
        }

    def get_module_layer(self, module_path: str) -> str:
        """获取模块所属层级"""
        parts = module_path.replace("\\", "/").split("/")
        for part in parts:
            if part in self.layer_hierarchy:
                return part
        return "unknown"

    def is_factory_file(self, file_path: str) -> bool:
        """判断是否为工厂文件"""
        file_name = os.path.basename(file_path).lower()
        return "factory" in file_name

    def extract_imports(self, file_path: str) -> set[str]:
        """提取文件中的导入依赖"""
        imports = set()
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            tree = ast.parse(content)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.add(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.add(node.module)
        except Exception as e:
            print(f"Warning: Failed to parse {file_path}: {e}")

        return imports

    def build_dependency_graph(self):
        """构建依赖关系图"""
        print("🔍 扫描项目文件...")

        for root, dirs, files in os.walk(self.project_root):
            # 跳过不必要的目录
            dirs[:] = [
                d
                for d in dirs
                if not d.startswith(".") and d not in ["__pycache__", "node_modules"]
            ]

            for file in files:
                if file.endswith(".py"):
                    file_path = os.path.join(root, file)
                    rel_path = os.path.relpath(file_path, self.project_root)
                    module_name = rel_path.replace("\\", ".").replace("/", ".").replace(".py", "")

                    if self.is_factory_file(file_path):
                        self.factory_files.add(module_name)

                    imports = self.extract_imports(file_path)

                    # 过滤项目内部依赖
                    for imp in imports:
                        if self.is_internal_module(imp):
                            self.dependencies[module_name].add(imp)

                            # 检查层级违规
                            self.check_layer_violation(module_name, imp)

    def is_internal_module(self, module_name: str) -> bool:
        """判断是否为项目内部模块"""
        internal_prefixes = [
            "zui",
            "zapi",
            "zservices",
            "zcore",
            "zinfra",
            "trad_data",
            "share",
            "strategies",
            "contracts",
        ]
        return any(module_name.startswith(prefix) for prefix in internal_prefixes)

    def check_layer_violation(self, from_module: str, to_module: str):
        """检查层级依赖违规"""
        from_layer = self.get_module_layer(from_module)
        to_layer = self.get_module_layer(to_module)

        if from_layer in self.layer_hierarchy and to_layer in self.layer_hierarchy:
            from_level = self.layer_hierarchy[from_layer]
            to_level = self.layer_hierarchy[to_layer]

            # 上层不能依赖下层（数字越小层级越高）
            if (
                from_level < to_level
                and from_layer != "tests"
                and from_layer != "scripts"
                and from_layer != "tools"
            ):
                self.layer_violations.append(
                    (from_module, to_module, f"{from_layer} -> {to_layer}")
                )

    def find_circular_dependencies(self) -> list[list[str]]:
        """使用DFS查找循环依赖"""
        visited = set()
        rec_stack = set()
        cycles = []

        def dfs(node: str, path: list[str]) -> bool:
            if node in rec_stack:
                # 找到循环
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
                if dfs(neighbor, path):
                    pass  # 继续查找其他循环

            rec_stack.remove(node)
            path.pop()
            return False

        for node in self.dependencies:
            if node not in visited:
                dfs(node, [])

        return cycles

    def analyze_factory_dependencies(self):
        """分析工厂文件的依赖关系"""
        print("\n🏭 工厂文件依赖分析:")

        factory_deps = {}
        for factory in self.factory_files:
            deps = self.dependencies.get(factory, set())
            factory_deps[factory] = deps

            print(f"\n📁 {factory}:")
            if deps:
                for dep in sorted(deps):
                    layer_info = f"[{self.get_module_layer(dep)}]"
                    print(f"  └─ {dep} {layer_info}")
            else:
                print("  └─ 无依赖")

        # 检查工厂间的相互依赖
        print("\n🔄 工厂间相互依赖:")
        factory_cross_deps = []
        for factory1 in self.factory_files:
            for factory2 in self.factory_files:
                if factory1 != factory2:
                    if factory2 in self.dependencies.get(factory1, set()):
                        factory_cross_deps.append((factory1, factory2))

        if factory_cross_deps:
            for f1, f2 in factory_cross_deps:
                print(f"  ⚠️  {f1} -> {f2}")
        else:
            print("  ✅ 无工厂间直接依赖")

        return factory_deps

    def generate_report(self):
        """生成分析报告"""
        print("=" * 80)
        print("🔍 循环依赖深度分析报告")
        print("=" * 80)

        # 构建依赖图
        self.build_dependency_graph()

        # 基本统计
        print("\n📊 基本统计:")
        print(f"  总模块数: {len(self.dependencies)}")
        print(f"  工厂文件数: {len(self.factory_files)}")
        print(f"  总依赖关系数: {sum(len(deps) for deps in self.dependencies.values())}")

        # 工厂文件分析
        # factory_deps = self.analyze_factory_dependencies()  # Unused variable removed

        # 循环依赖检测
        print("\n🔄 循环依赖检测:")
        cycles = self.find_circular_dependencies()

        if cycles:
            print(f"  ❌ 发现 {len(cycles)} 个循环依赖:")
            for i, cycle in enumerate(cycles, 1):
                print(f"\n  循环 {i}:")
                for j, module in enumerate(cycle):
                    if j < len(cycle) - 1:
                        print(f"    {module}")
                        print("    ↓")
                    else:
                        print(f"    {module} (回到起点)")
        else:
            print("  ✅ 未发现循环依赖")

        # 层级违规检测
        print("\n🏗️ 架构层级违规检测:")
        if self.layer_violations:
            print(f"  ❌ 发现 {len(self.layer_violations)} 个层级违规:")
            for from_mod, to_mod, violation in self.layer_violations[:10]:  # 只显示前10个
                print(f"    {violation}: {from_mod} -> {to_mod}")
            if len(self.layer_violations) > 10:
                print(f"    ... 还有 {len(self.layer_violations) - 10} 个违规")
        else:
            print("  ✅ 无层级违规")

        # 建议
        print("\n💡 修复建议:")
        if cycles:
            print("  1. 循环依赖修复:")
            print("     - 引入抽象接口层 (share/interfaces/)")
            print("     - 使用依赖注入模式")
            print("     - 重构为单向依赖")

        if self.layer_violations:
            print("  2. 层级违规修复:")
            print("     - 遵循五层架构依赖规范")
            print("     - 上层模块不应依赖下层模块")
            print("     - 使用share层进行跨层通信")

        if len(self.factory_files) > 5:
            print("  3. 工厂模式优化:")
            print("     - 考虑统一服务工厂")
            print("     - 减少工厂文件数量")
            print("     - 使用依赖注入容器")


def main():
    """主函数"""
    project_root = "/app"  # Docker容器内的项目路径

    analyzer = CircularDependencyAnalyzer(project_root)
    analyzer.generate_report()


if __name__ == "__main__":
    main()
