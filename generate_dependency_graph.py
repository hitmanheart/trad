#!/usr/bin/env python3
"""
依赖图生成工具
生成项目依赖关系的可视化图表
"""

import ast
import os
from collections import defaultdict

import matplotlib
import matplotlib.pyplot as plt
import networkx as nx

matplotlib.use("Agg")  # 使用非交互式后端


def find_imports(file_path):
    """提取文件中的import语句"""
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
    except Exception:
        return []


def build_dependency_graph():
    """构建依赖图"""
    graph = defaultdict(set)
    modules = set()

    # 扫描所有Python文件
    for root, dirs, files in os.walk("."):
        # 跳过一些目录
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith(".") and d not in ["__pycache__", "node_modules", "venv", "env"]
        ]

        for file in files:
            if file.endswith(".py"):
                file_path = os.path.join(root, file)
                # 转换为模块名
                module_name = file_path.replace(".\\", "").replace("\\", ".").replace(".py", "")
                if module_name.endswith(".__init__"):
                    module_name = module_name[:-9]

                modules.add(module_name)
                imports = find_imports(file_path)

                for imp in imports:
                    # 只关注项目内部的导入
                    if imp.startswith(
                        (
                            "core",
                            "api",
                            "ui",
                            "backtest",
                            "trad_data",
                            "indicators",
                            "news",
                            "services",
                            "strategies",
                        )
                    ):
                        graph[module_name].add(imp)

    return graph, modules


def create_top_level_graph(graph):
    """创建顶级模块依赖图"""
    top_level_deps = defaultdict(set)

    for module, deps in graph.items():
        # 提取顶级模块
        if "." in module:
            top_module = module.split(".")[0]
        else:
            top_module = module

        for dep in deps:
            if "." in dep:
                dep_top = dep.split(".")[0]
            else:
                dep_top = dep

            if top_module != dep_top:
                top_level_deps[top_module].add(dep_top)

    return top_level_deps


def create_core_submodule_graph(graph):
    """创建core子模块依赖图"""
    core_deps = defaultdict(set)

    for module, deps in graph.items():
        if module.startswith("core."):
            parts = module.split(".")
            if len(parts) >= 2:
                submodule = parts[1]

                for dep in deps:
                    if dep.startswith("core."):
                        dep_parts = dep.split(".")
                        if len(dep_parts) >= 2:
                            dep_submodule = dep_parts[1]
                            if submodule != dep_submodule:
                                core_deps[submodule].add(dep_submodule)

    return core_deps


def visualize_graph(deps_dict, title, filename):
    """可视化依赖图"""
    G = nx.DiGraph()

    # 添加节点和边
    for module, deps in deps_dict.items():
        G.add_node(module)
        for dep in deps:
            G.add_edge(module, dep)

    if not G.nodes():
        print(f"No nodes to visualize for {title}")
        return

    plt.figure(figsize=(12, 8))

    # 使用spring layout
    pos = nx.spring_layout(G, k=2, iterations=50)

    # 绘制节点
    nx.draw_networkx_nodes(G, pos, node_color="lightblue", node_size=1000, alpha=0.7)

    # 绘制边
    nx.draw_networkx_edges(G, pos, edge_color="gray", arrows=True, arrowsize=20, alpha=0.6)

    # 绘制标签
    nx.draw_networkx_labels(G, pos, font_size=8, font_weight="bold")

    plt.title(title, fontsize=14, fontweight="bold")
    plt.axis("off")
    plt.tight_layout()
    plt.savefig(filename, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"Saved {title} to {filename}")


def analyze_complexity(graph):
    """分析依赖复杂度"""
    print("\n=== 依赖复杂度分析 ===")

    # 计算每个模块的出度（依赖数量）
    out_degrees = {}
    in_degrees = defaultdict(int)

    for module, deps in graph.items():
        out_degrees[module] = len(deps)
        for dep in deps:
            in_degrees[dep] += 1

    # 最高出度（依赖最多的模块）
    top_out = sorted(out_degrees.items(), key=lambda x: x[1], reverse=True)[:5]
    print("\n依赖最多的模块:")
    for module, count in top_out:
        if count > 0:
            print(f"  {module}: {count} 个依赖")

    # 最高入度（被依赖最多的模块）
    top_in = sorted(in_degrees.items(), key=lambda x: x[1], reverse=True)[:5]
    print("\n被依赖最多的模块:")
    for module, count in top_in:
        if count > 0:
            print(f"  {module}: 被 {count} 个模块依赖")


def main():
    print("正在分析项目依赖关系...")
    graph, modules = build_dependency_graph()

    print(f"扫描了 {len(modules)} 个模块")

    # 创建顶级模块依赖图
    top_level_deps = create_top_level_graph(graph)
    print("\n顶级模块依赖关系:")
    for module, deps in top_level_deps.items():
        if deps:
            print(f"  {module} -> {', '.join(sorted(deps))}")

    # 创建core子模块依赖图
    core_deps = create_core_submodule_graph(graph)
    if core_deps:
        print("\nCore子模块依赖关系:")
        for module, deps in core_deps.items():
            if deps:
                print(f"  core.{module} -> core.{', core.'.join(sorted(deps))}")

    # 生成可视化图表
    visualize_graph(top_level_deps, "顶级模块依赖图", "top_level_dependencies.png")

    if core_deps:
        visualize_graph(core_deps, "Core子模块依赖图", "core_submodule_dependencies.png")

    # 分析复杂度
    analyze_complexity(graph)

    # 检查潜在问题
    print("\n=== 潜在问题分析 ===")

    # 检查是否有孤立模块
    isolated_modules = []
    for module in modules:
        if module not in graph and not any(module in deps for deps in graph.values()):
            isolated_modules.append(module)

    if isolated_modules:
        print(f"\n发现 {len(isolated_modules)} 个孤立模块（既不依赖其他模块，也不被依赖）:")
        for module in isolated_modules[:10]:  # 只显示前10个
            print(f"  {module}")
        if len(isolated_modules) > 10:
            print(f"  ... 还有 {len(isolated_modules) - 10} 个")

    # 检查高度耦合的模块
    high_coupling = []
    for module, deps in graph.items():
        if len(deps) > 10:  # 依赖超过10个模块
            high_coupling.append((module, len(deps)))

    if high_coupling:
        print(f"\n发现 {len(high_coupling)} 个高度耦合的模块（依赖>10个模块）:")
        for module, count in sorted(high_coupling, key=lambda x: x[1], reverse=True)[:5]:
            print(f"  {module}: {count} 个依赖")


if __name__ == "__main__":
    main()
