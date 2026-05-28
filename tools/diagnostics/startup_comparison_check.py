#!/usr/bin/env python3
"""
Import Cost Analysis Script
分析各个模块的导入成本，特别是zcore.kernel.types等重度依赖
"""

import importlib
import sys
import time
from typing import Any


def measure_import_time(module_name: str) -> tuple[float, bool]:
    """测量单个模块的导入时间"""
    start_time = time.time()
    try:
        importlib.import_module(module_name)
        import_time = time.time() - start_time
        return import_time, True
    except (ImportError, ModuleNotFoundError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        import_time = time.time() - start_time
        print(f"Failed to import {module_name}: {e}")
        return import_time, False


def analyze_heavy_dependencies() -> dict[str, float]:
    """分析重度依赖模块的导入成本"""
    heavy_modules = [
        "zcore.kernel.types",
        "zcore.kernel",
        "zcore",
        "zinfra.config.unified_data_type_manager",
        "zinfra.base.audit",
        "zinfra.logging",
        "zinfra.di",
        "share.types",
        "share.interfaces",
        "pandas",
        "numpy",
        "streamlit",
    ]

    results = {}
    print("=== Heavy Dependencies Import Analysis ===")

    for module in heavy_modules:
        import_time, success = measure_import_time(module)
        results[module] = import_time
        status = "✓" if success else "✗"
        print(f"{status} {module:<40} {import_time:.4f}s")

    return results


def analyze_zcore_submodules() -> dict[str, float]:
    """详细分析zcore子模块的导入成本"""
    zcore_modules = [
        "zcore.kernel.types",
        "zcore.kernel.data_types",
        "zcore.kernel.enums",
        "zcore.kernel.base",
        "zcore.domain",
        "zcore.interfaces",
        "zcore.utils",
        "zcore.enums",
    ]

    results = {}
    print("\n=== ZCore Submodules Analysis ===")

    for module in zcore_modules:
        import_time, success = measure_import_time(module)
        results[module] = import_time
        status = "✓" if success else "✗"
        print(f"{status} {module:<35} {import_time:.4f}s")

    return results


def test_lazy_import_strategy() -> dict[str, float]:
    """测试延迟导入策略的效果"""
    print("\n=== Lazy Import Strategy Test ===")

    # 测试直接导入
    start_time = time.time()
    try:
        direct_import_time = time.time() - start_time
        print(f"Direct import DataType: {direct_import_time:.4f}s")
    except (ImportError, ModuleNotFoundError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        print(f"Direct import failed: {e}")
        direct_import_time = 0

    # 测试延迟导入函数
    def lazy_get_data_type() -> Any:
        from share.types import DataType

        return DataType

    start_time = time.time()
    lazy_func_creation = time.time() - start_time
    print(f"Lazy function creation: {lazy_func_creation:.4f}s")

    start_time = time.time()
    try:
        _ = lazy_get_data_type()
        lazy_execution_time = time.time() - start_time
        print(f"Lazy function execution: {lazy_execution_time:.4f}s")
    except (ImportError, ModuleNotFoundError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        print(f"Lazy execution failed: {e}")
        lazy_execution_time = 0

    return {
        "direct_import": direct_import_time,
        "lazy_creation": lazy_func_creation,
        "lazy_execution": lazy_execution_time,
    }


def generate_optimization_recommendations(results: dict[str, float]) -> list[str]:
    """基于分析结果生成优化建议"""
    recommendations = []

    # 找出最耗时的模块
    sorted_results = sorted(results.items(), key=lambda x: x[1], reverse=True)
    top_heavy = sorted_results[:5]

    print("\n=== Optimization Recommendations ===")
    print("Top 5 heaviest imports:")
    for module, time_cost in top_heavy:
        print(f"  {module}: {time_cost:.4f}s")

    # 生成具体建议
    for module, time_cost in top_heavy:
        if time_cost > 1.0:  # 超过1秒的模块
            if "zcore.kernel.types" in module:
                recommendations.append(
                    f"Consider lazy loading for {module} (cost: {time_cost:.4f}s)"
                )
            elif "pandas" in module or "numpy" in module:
                recommendations.append(
                    f"Consider conditional import for {module} (cost: {time_cost:.4f}s)"
                )
            elif "streamlit" in module:
                recommendations.append(
                    f"Move {module} to UI-specific modules (cost: {time_cost:.4f}s)"
                )
            else:
                recommendations.append(f"Analyze and optimize {module} (cost: {time_cost:.4f}s)")

    return recommendations


def main() -> None:
    """主函数"""
    print("Starting comprehensive import cost analysis...")
    print(f"Python version: {sys.version}")
    print(f"Current working directory: {sys.path[0]}")

    # 分析重度依赖
    heavy_results = analyze_heavy_dependencies()

    # 分析zcore子模块
    zcore_results = analyze_zcore_submodules()

    # 测试延迟导入策略
    lazy_results = test_lazy_import_strategy()

    # 合并结果
    all_results = {**heavy_results, **zcore_results}

    # 生成优化建议
    recommendations = generate_optimization_recommendations(all_results)

    # 输出总结
    print("\n=== Summary ===")
    total_time = sum(all_results.values())
    print(f"Total analyzed import time: {total_time:.4f}s")
    print(f"Average import time: {total_time / len(all_results):.4f}s")

    print("\n=== Lazy Import Strategy Results ===")
    for strategy, time_cost in lazy_results.items():
        print(f"{strategy}: {time_cost:.4f}s")

    print("\n=== Recommendations ===")
    for i, rec in enumerate(recommendations, 1):
        print(f"{i}. {rec}")

    if not recommendations:
        print("No specific optimization recommendations at this time.")


if __name__ == "__main__":
    main()
